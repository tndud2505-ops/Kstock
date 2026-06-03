from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from subprocess import run
from typing import Any


_ROOT = Path(__file__).resolve().parents[2]
_VENDOR_ROOT = _ROOT / "third_party" / "ai4finance"


def _short_commit(commit: str | None) -> str | None:
    if not commit:
        return None
    value = str(commit).strip()
    return value[:8] if value else None


def _git_head(repo_path: Path) -> str | None:
    if not repo_path.exists():
        return None
    try:
        completed = run(
            ["git", "-C", str(repo_path), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    head = (completed.stdout or "").strip()
    return head or None


def _list_python_stems(path: Path, *, limit: int = 6) -> list[str]:
    if not path.exists():
        return []
    stems: list[str] = []
    for file in sorted(path.glob("*.py")):
        if file.stem.startswith("_") or file.stem == "__init__":
            continue
        stems.append(file.stem)
        if len(stems) >= limit:
            break
    return stems


def _count_python_files(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for file in path.rglob("*.py") if file.stem != "__init__")


def _load_lines(path: Path, *, limit: int = 3) -> list[str]:
    if not path.exists():
        return []
    out: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        out.append(line)
        if len(out) >= limit:
            break
    return out


@lru_cache(maxsize=1)
def build_ai4finance_vendor_snapshot() -> dict[str, Any]:
    finnlp_root = _VENDOR_ROOT / "FinNLP"
    fingpt_root = _VENDOR_ROOT / "FinGPT"
    finrl_root = _VENDOR_ROOT / "FinRL-Trading"

    finnlp_news_root = finnlp_root / "finnlp" / "data_sources" / "news"
    finnlp_announcement_root = finnlp_root / "finnlp" / "data_sources" / "company_announcement"
    fingpt_benchmark_root = fingpt_root / "fingpt" / "FinGPT_Benchmark" / "benchmarks"
    fingpt_template_path = fingpt_benchmark_root / "sentiment_templates.txt"
    finrl_strategy_root = finrl_root / "src" / "strategies"
    finrl_adaptive_root = finrl_strategy_root / "adaptive_rotation"

    finnlp_commit = _git_head(finnlp_root)
    fingpt_commit = _git_head(fingpt_root)
    finrl_commit = _git_head(finrl_root)

    return {
        "vendor_root": str(_VENDOR_ROOT),
        "finnlp": {
            "repo": "AI4Finance-Foundation/FinNLP",
            "available": finnlp_root.exists(),
            "path": str(finnlp_root),
            "commit": finnlp_commit,
            "commit_short": _short_commit(finnlp_commit),
            "news_collector_count": _count_python_files(finnlp_news_root),
            "announcement_collector_count": _count_python_files(finnlp_announcement_root),
            "news_collectors": _list_python_stems(finnlp_news_root),
            "announcement_collectors": _list_python_stems(finnlp_announcement_root),
        },
        "fingpt": {
            "repo": "AI4Finance-Foundation/FinGPT",
            "available": fingpt_root.exists(),
            "path": str(fingpt_root),
            "commit": fingpt_commit,
            "commit_short": _short_commit(fingpt_commit),
            "benchmark_task_count": _count_python_files(fingpt_benchmark_root),
            "benchmark_tasks": _list_python_stems(fingpt_benchmark_root),
            "sentiment_templates": _load_lines(fingpt_template_path, limit=3),
        },
        "finrl": {
            "repo": "AI4Finance-Foundation/FinRL-Trading",
            "available": finrl_root.exists(),
            "path": str(finrl_root),
            "commit": finrl_commit,
            "commit_short": _short_commit(finrl_commit),
            "strategy_file_count": _count_python_files(finrl_strategy_root),
            "strategy_modules": _list_python_stems(finrl_strategy_root),
            "adaptive_rotation_modules": _list_python_stems(finrl_adaptive_root),
        },
    }


def build_stock_ai_upstream_payload(*, source_mix: list[str] | None = None) -> dict[str, Any]:
    snapshot = build_ai4finance_vendor_snapshot()
    normalized_sources = [str(item).strip().lower() for item in (source_mix or []) if str(item).strip()]
    finnlp = snapshot["finnlp"]
    fingpt = snapshot["fingpt"]
    return {
        "vendor_root": snapshot["vendor_root"],
        "finnlp": {
            "available": finnlp["available"],
            "repo": finnlp["repo"],
            "commit_short": finnlp["commit_short"],
            "news_collector_count": finnlp["news_collector_count"],
            "announcement_collector_count": finnlp["announcement_collector_count"],
            "source_mix": normalized_sources,
            "suggested_collectors": finnlp["news_collectors"][:3],
        },
        "fingpt": {
            "available": fingpt["available"],
            "repo": fingpt["repo"],
            "commit_short": fingpt["commit_short"],
            "benchmark_task_count": fingpt["benchmark_task_count"],
            "prompt_templates": fingpt["sentiment_templates"],
        },
    }
