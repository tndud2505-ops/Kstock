"""Prepare evidence and package screenshot explanations for the KSTOCK feature agent.

This helper does not call a model, publish, or execute browser page instructions.
The project skill owns reasoning and the existing site harness owns validation.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
KST = dt.timezone(dt.timedelta(hours=9), "Asia/Seoul")


def git(*args: str) -> dict:
    result = subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=30, check=False,
    )
    return {"exit_code": result.returncode, "output": result.stdout.strip(),
            "error": result.stderr.strip()}


def aside_cli() -> str | None:
    """Only resolve explicit/normal executable paths; never read auth/profile data."""
    configured = os.environ.get("ASIDE_CLI_PATH")
    if configured:
        target = Path(configured).expanduser()
        if not target.is_file():
            raise ValueError("ASIDE_CLI_PATH does not name an existing file")
        return str(target.resolve())
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        installed = Path(local_app_data) / "Aside/CLI/current/aside.exe"
        if installed.is_file():
            return str(installed.resolve())
    return None


def prepare() -> Path:
    now = dt.datetime.now(KST)
    app = ROOT / "public-web/src/app/App.tsx"
    if not app.is_file() or not (ROOT / "scripts/run_kstock_site_harness.ps1").is_file():
        raise RuntimeError("This checkout is missing the public app or canonical site harness")
    source = app.read_text(encoding="utf-8-sig")
    routes = re.findall(r'<Route\s+path="([^"]+)"', source)
    if re.search(r"<Route\s+index\b", source):
        routes.insert(0, "/")
    reports = ROOT / "docs/research/feature-evolution"
    report_files = sorted(reports.glob("????-??-??.md")) if reports.exists() else []
    source_head = git("rev-parse", "HEAD")
    branch = git("branch", "--show-current")
    public_changes = git(
        "status", "--short", "--untracked-files=normal", "--", "public-web/src", "ui-shared")
    if any(item["exit_code"] != 0 for item in (source_head, branch, public_changes)):
        raise RuntimeError("Git identity/status unavailable; resolve it before implementation or publication")
    output = ROOT / "tmp/feature-evolution" / now.date().isoformat() / "context.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    packet = {
        "checked_at": now.isoformat(timespec="seconds"),
        "workspace": str(ROOT),
        "source_head": source_head,
        "branch": branch,
        "public_source_changes": public_changes,
        "routes_from_source_not_browser_proof": routes,
        "aside_cli_path": aside_cli(),
        "aside_status": "not_probed",
        "latest_report": str(report_files[-1]) if report_files else None,
        "ledger": str(ROOT / "docs/research/tradingview-feature-evolution.md"),
        "skill": str(ROOT / ".agents/skills/kstock-feature-evolution/SKILL.md"),
        "site_harness": str(ROOT / "scripts/run_kstock_site_harness.ps1"),
        "preview_url": "http://127.0.0.1:4275/anomaly",
        "user_explanation": {
            "command": "explain",
            "output": str(output.parent / "user-brief.md"),
            "instruction": "Show real comparison screenshots inline in the user reply, with what to look at, the difference, benefit and minimum useful change. A saved image path alone is not delivery.",
            "direct_use": "Record source URL, starting state, action/result steps and restoration with explain. Review relevant official video when available; record its URL, viewed time range and observation. Video/menu presence alone is not an applied-feature test. Reuse recent matching evidence; label unverified or inaccessible scope.",
        },
        "next_action": "Read the skill; verify Aside and current browser/source evidence before choosing work.",
    }
    temporary = output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(output)
    return output


def observe(url: str) -> Path:
    """Read a known public source or the canonical preview through Aside itself."""
    parsed = urlparse(url)
    official = parsed.scheme == "https" and parsed.port in (None, 443) and parsed.hostname in {
        "www.tradingview.com", "tradingview.com", "kr.tradingview.com", "docs.aside.com"}
    preview = parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port == 4275
    if parsed.username or parsed.password or not (official or preview):
        raise ValueError("Observe accepts official TradingView/Aside HTTPS pages or the public preview on 127.0.0.1:4275")
    executable = aside_cli()
    if not executable:
        raise RuntimeError("Aside CLI unavailable; use native browser fallback and record that limitation")
    now = dt.datetime.now(KST)
    output_dir = ROOT / "tmp/feature-evolution" / now.date().isoformat()
    output_dir.mkdir(parents=True, exist_ok=True)
    kind = "preview" if preview else "external"
    stem = f"{kind}-{now.strftime('%H%M%S%f')}"
    # One-shot REPL, documented open/snapshot/close APIs, no model task or shell.
    code = (
        f"const observedPage = await openTab({json.dumps(url)}); "
        "try { console.log((await snapshot(observedPage, { interactive: true })).tree); } "
        "finally { await closeTab(observedPage); }"
    )
    result = subprocess.run(
        [executable, "repl", "--host", "local", code], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=135, check=False,
    )
    snapshot_file = output_dir / f"{stem}-snapshot.txt"
    snapshot_file.write_text(result.stdout, encoding="utf-8")
    browser_error = "chrome-error://" in result.stdout or "ERR_CONNECTION_REFUSED" in result.stdout
    receipt = output_dir / f"{stem}-observation.json"
    receipt.write_text(json.dumps({
        "checked_at": now.isoformat(timespec="seconds"), "requested_url": url,
        "transport": "aside-repl-local", "cli": executable,
        "exit_code": result.returncode, "snapshot": str(snapshot_file),
        "browser_error_page": browser_error,
        "error": result.stderr.strip(),
        "interpretation": "Command receipt only; inspect snapshot title, URL, content and loading state before claiming feature evidence.",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Aside observation failed; inspect {receipt}")
    if browser_error:
        raise RuntimeError(f"Aside reached a browser error page; inspect {receipt}")
    return receipt


def explain(args: argparse.Namespace) -> Path:
    """Package already-reviewed captures for the user; never invent browser proof."""
    day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(KST).date()
    required = ("title", "finding", "benefit", "minimum")
    if any(not getattr(args, key, None) for key in required):
        raise ValueError("explain requires --title, --finding, --benefit and --minimum")
    lines = [f"**{args.title}**", "", args.finding, ""]
    for label, filename, caption in args.shot or []:
        image = Path(filename).expanduser().resolve()
        if not image.is_file() or image.stat().st_size == 0:
            raise ValueError(f"Screenshot is missing or empty: {image}")
        if image.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            raise ValueError(f"Use a browser screenshot image: {image}")
        safe_label = label.replace("[", "(").replace("]", ")")
        lines.extend([f"**{label}** — {caption}", "",
                      f"![{safe_label}](<{image.as_posix()}>)", ""])
    if not args.shot:
        lines.extend(["캡처 미첨부: 실제 화면 비교는 미검증입니다.", ""])
    # These are observations supplied by the reviewer, not actions executed or verified by this helper.
    if any(getattr(args, key, None) for key in ("source_url", "start_state", "step", "restore", "video")):
        lines.extend(["**직접 사용 기록**" if args.step else "**참고 자료·확인 범위**", ""])
        if args.source_url:
            lines.extend([f"확인한 화면: {args.source_url}", ""])
        if args.start_state:
            lines.extend([f"시작 상태: {args.start_state}", ""])
        for action, result in args.step or []:
            lines.append(f"- {action} → {result}")
        if args.step:
            lines.append("")
        if args.restore:
            lines.extend([f"원복 확인: {args.restore}", ""])
        for url, time_range, publisher, observation in args.video or []:
            lines.extend([f"영상 참고: {url} · 게시자 {publisher} · 확인 구간 {time_range}", observation, ""])
    lines.extend([f"**사용자 이점:** {args.benefit}", "",
                  f"**최소 제안:** {args.minimum}", ""])
    if args.limitation:
        lines.extend([f"**확인 범위:** {args.limitation}", ""])
    output = ROOT / "tmp/feature-evolution" / day.isoformat() / "user-brief.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "observe", "explain"))
    parser.add_argument("--url", help="Official source or canonical public preview URL for observe")
    parser.add_argument("--date", help="Actual observation date YYYY-MM-DD for explain; defaults to today in KST")
    parser.add_argument("--title", help="Short user-facing recommendation title")
    parser.add_argument("--finding", help="Observed difference, separated from inference")
    parser.add_argument("--shot", nargs=3, action="append", metavar=("LABEL", "IMAGE", "CAPTION"),
                        help="Repeat for each real capture: label, existing image path, what the user should inspect")
    parser.add_argument("--benefit", help="Concrete user benefit")
    parser.add_argument("--minimum", help="Smallest useful proposed change")
    parser.add_argument("--limitation", help="Access, date, source or unverified-scope limitation")
    parser.add_argument("--source-url", help="Actual site URL used; a link alone does not prove interaction")
    parser.add_argument("--start-state", help="Observed starting symbol, interval, settings and saved layout state")
    parser.add_argument("--step", nargs=2, action="append", metavar=("ACTION", "RESULT"),
                        help="Repeat for actual action and visible result; name TradingView/KSTOCK in ACTION when comparing surfaces")
    parser.add_argument("--restore", help="Observed restoration outcome, including any unresolved changes")
    parser.add_argument("--video", nargs=4, action="append", metavar=("URL", "TIME_RANGE", "PUBLISHER", "OBSERVATION"),
                        help="Optional viewed video URL, time range, manually checked publisher and observation")
    args = parser.parse_args()
    if args.command == "observe" and not args.url:
        parser.error("observe requires --url")
    try:
        if args.command == "prepare":
            path = prepare()
        elif args.command == "observe":
            path = observe(args.url)
        else:
            path = explain(args)
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "evidence": str(path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
