from __future__ import annotations

from dataclasses import dataclass
import re
from pathlib import Path
from typing import Iterable

from common.code_graph_index import load_code_graph_index


_ALLOWED_CODE_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".ps1",
    ".bat",
    ".json",
}
_SKIP_DIR_NAMES = {
    ".git",
    ".venv",
    ".venv.old.64bit",
    "node_modules",
    "__pycache__",
    "cache",
    "output",
    "outputs",
    "tmp",
    ".workbench",
    "third_party",
    ".codex_tmp",
}
_CORE_ENTRY_DOCS = [
    "AGENTS.md",
    "AI_CONTEXT.md",
    "docs/project-map.md",
    "docs/process/operating-system.md",
]
_ROUTE_ALIASES = {
    "scan-sector-context-weakening": (
        "scan",
        "sector",
        "context",
        "ctx",
        "rs",
        "scanner",
        "\uc2a4\uce94",
        "\uc139\ud130",
        "\ubb38\ub9e5",
        "\uc57d\ud654",
        "\uac15\ub3c4",
    ),
    "recommendation-trade-plan-preclose-entry": (
        "recommendation",
        "trade plan",
        "preclose",
        "strategy",
        "pullback",
        "breakout",
        "rebound",
        "entry",
        "\ucd94\ucc9c",
        "\uc804\ub7b5",
        "\ub20c\ub9bc",
        "\ub3cc\ud30c",
        "\ubc18\ub4f1",
        "\uc885\uac00",
        "\ub9e4\ub9e4",
    ),
    "short-term-simulation-replay-public-summary": (
        "simulation",
        "shortterm simulation",
        "simulation summary",
        "replay surface",
        "backtest",
        "summary api",
        "\uc2dc\ubbac\ub808\uc774\uc158",
        "\ubc31\ud14c\uc2a4\ud2b8",
        "\uc694\uc57d",
        "\ub9ac\ud50c\ub808\uc774",
    ),
    "autotrade-execution-broker-risk": (
        "autotrade",
        "execution",
        "broker",
        "risk",
        "gateway",
        "order",
        "live",
        "cancel",
        "aws",
        "intraday",
        "deploy",
        "deployment",
        "pending order",
        "\uc790\ub3d9\ub9e4\ub9e4",
        "\uc8fc\ubb38",
        "\ub9ac\uc2a4\ud06c",
        "\ube0c\ub85c\ucee4",
        "\uac8c\uc774\ud2b8\uc6e8\uc774",
        "\uc2e4\ud589",
        "\uc7a5\uc911",
        "\ubc30\ud3ec",
        "\ubbf8\uccb4\uacb0",
        "\uc0ac\uc774\ud2b8 \ub370\uc774\ud130",
    ),
    "automation-readiness-long-term-engine": (
        "longterm engine",
        "rebalance",
        "execution policy",
        "next session",
        "pre live",
        "full verification",
        "go no go",
        "automation",
        "readiness",
        "\uc7a5\uae30 \uc5d4\uc9c4",
        "\ub9ac\ubc38\ub7f0\uc2f1",
        "\uc2e4\ud589 \uc815\ucc45",
        "\ub2e4\uc74c \uc138\uc158",
        "\uc0ac\uc804 \uc810\uac80",
        "\uc790\ub3d9\ud654",
    ),
    "web-ui": (
        "ui",
        "frontend",
        "page",
        "screen",
        "layout",
        "copy",
        "public",
        "operator",
        "scanner",
        "longterm",
        "stock detail",
        "web",
        "\ud654\uba74",
        "\ud398\uc774\uc9c0",
        "\ubb38\uad6c",
        "\uc6f9",
        "\uc0b0\uc5c5",
    ),
    "research-news-disclosures": (
        "research",
        "news",
        "disclosure",
        "event",
        "source",
        "industry",
        "evidence",
        "taxonomy",
        "\ub274\uc2a4",
        "\uacf5\uc2dc",
        "\ub9ac\uc11c\uce58",
        "\uc7a5\uae30",
        "\uadfc\uac70",
        "\uc774\ubca4\ud2b8",
    ),
    "documentation-memory-cleanup": (
        "docs",
        "wiki",
        "memory",
        "cleanup",
        "history",
        "decision",
        "record",
        "\ubb38\uc11c",
        "\uc704\ud0a4",
        "\uc815\ub9ac",
        "\uae30\ub85d",
    ),
    "test-maintenance-verification": (
        "test",
        "tests",
        "testing",
        "pytest",
        "suite",
        "quick",
        "slow",
        "verification",
        "regression",
        "\ud14c\uc2a4\ud2b8",
        "\uac80\uc99d",
        "\ud68c\uadc0",
    ),
    "trading-strategy-review-agent": (
        "review",
        "loss",
        "replay",
        "postmarket",
        "trading review",
        "simulation review",
        "\uc190\uc2e4",
        "\ub9ac\ubdf0",
        "\uc2dc\ubbac\ub808\uc774\uc158 \ub9ac\ubdf0",
        "\ub9ac\ud50c\ub808\uc774",
        "\uac70\ub798 \ub9ac\ubdf0",
    ),
}
_TOKEN_SYNONYMS = {
    "\ub274\uc2a4": {"news"},
    "\uacf5\uc2dc": {"disclosure"},
    "\uc7a5\uae30": {"longterm", "research"},
    "\uc804\ub7b5": {"strategy"},
    "\uc704\ud0a4": {"wiki"},
    "\ubb38\uc11c": {"docs"},
    "\ud654\uba74": {"ui", "screen"},
    "\ud398\uc774\uc9c0": {"page"},
    "\uc0b0\uc5c5": {"industry", "longterm"},
    "\uc790\ub3d9\ub9e4\ub9e4": {"autotrade"},
    "\ub9e4\ub9e4": {"trade"},
    "\ucd94\ucc9c": {"recommendation"},
    "\uc2dc\ubbac\ub808\uc774\uc158": {"simulation"},
    "\ub9ac\ud50c\ub808\uc774": {"replay"},
    "\ubc31\ud14c\uc2a4\ud2b8": {"backtest", "simulation"},
    "\ub9ac\ubc38\ub7f0\uc2f1": {"rebalance"},
    "\uc790\ub3d9\ud654": {"automation"},
    "\uc0ac\uc804": {"prelive", "verification"},
    "\uc810\uac80": {"readiness", "verification"},
    "\uc5d4\uc9c4": {"engine"},
}


@dataclass(frozen=True)
class RouteSpec:
    key: str
    title: str
    read_first_docs: tuple[str, ...]
    likely_code_entries: tuple[str, ...]
    auxiliary_entries: tuple[str, ...]


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    route_key: str
    route_title: str
    docs_to_read: tuple[str, ...]
    primary_code_files: tuple[str, ...]
    related_tests: tuple[str, ...]
    related_scripts: tuple[str, ...]
    why_matched: tuple[str, ...]


class WikiSeededCodeGraphRAG:
    def __init__(self, project_root: Path, graph_index_path: Path | None = None) -> None:
        self.project_root = project_root
        self.route_specs = _parse_project_map(project_root / "docs" / "project-map.md")
        self._route_file_cache: dict[str, tuple[str, ...]] = {}
        self._imports_cache: dict[str, set[str]] = {}
        self.graph_index_path = graph_index_path or (project_root / "cache" / "wiki_code_graph_index.json")
        self._graph_index = (
            load_code_graph_index(self.graph_index_path)
            if self.graph_index_path.exists()
            else None
        )
        self._graph_nodes = self._graph_index.get("nodes", {}) if self._graph_index else {}
        self._all_test_files = tuple(
            sorted(
                _relative_posix(path, project_root)
                for path in (project_root / "tests").rglob("test_*.py")
                if path.is_file()
            )
        )
        self._all_script_files = tuple(
            sorted(
                _relative_posix(path, project_root)
                for path in (project_root / "scripts").rglob("*")
                if path.is_file() and path.suffix.lower() in {".py", ".ps1", ".bat"}
            )
        )

    def retrieve(self, query: str, top_k: int = 10) -> RetrievalResult:
        route = self._select_route(query)
        route_files = self._route_files(route)
        code_files = [path for path in route_files if not path.startswith("tests/") and not path.startswith("scripts/")]
        scored_files = self._score_code_files(query, route, code_files)
        primary_code_files = tuple(path for path, _ in scored_files[:top_k])
        related_tests = self._score_support_files(
            query=query,
            route=route,
            candidate_paths=self._all_test_files,
            anchor_paths=primary_code_files,
            top_k=min(6, top_k),
        )
        route_scripts = tuple(path for path in route_files if path.startswith("scripts/"))
        if route_scripts:
            related_scripts = route_scripts[: min(6, len(route_scripts))]
        else:
            related_scripts = self._score_support_files(
                query=query,
                route=route,
                candidate_paths=self._all_script_files,
                anchor_paths=primary_code_files,
                top_k=min(6, top_k),
            )
        docs_to_read = tuple(dict.fromkeys([*_CORE_ENTRY_DOCS, *route.read_first_docs]).keys())
        why_matched = (
            f"route={route.key}",
            f"docs={len(route.read_first_docs)}",
            f"code_candidates={len(code_files)}",
            f"graph_index={'loaded' if self._graph_index else 'missing'}",
            f"anchors={', '.join(primary_code_files[:3])}" if primary_code_files else "anchors=none",
        )
        return RetrievalResult(
            query=query,
            route_key=route.key,
            route_title=route.title,
            docs_to_read=docs_to_read,
            primary_code_files=primary_code_files,
            related_tests=related_tests,
            related_scripts=related_scripts,
            why_matched=why_matched,
        )

    def _select_route(self, query: str) -> RouteSpec:
        normalized_query = query.casefold()
        review_tokens = (
            "review",
            "loss",
            "postmarket",
            "trading review",
            "replay",
            "\uc190\uc2e4",
            "\ub9ac\ubdf0",
            "\uac70\ub798 \ub9ac\ubdf0",
        )
        scored: list[tuple[int, RouteSpec]] = []
        for route in self.route_specs.values():
            score = 0
            for alias in _ROUTE_ALIASES.get(route.key, ()):
                alias_lower = alias.casefold()
                if alias_lower in normalized_query:
                    score += 4 if " " in alias_lower else 2
            for token in _keyword_tokens(route.title):
                if token and token in normalized_query:
                    score += 1
            if route.key == "research-news-disclosures" and any(
                token in normalized_query for token in ("news", "\ub274\uc2a4", "disclosure", "\uacf5\uc2dc")
            ):
                score += 2
            if route.key == "web-ui" and any(
                token in normalized_query for token in ("ui", "\ud654\uba74", "\ud398\uc774\uc9c0", "public", "web")
            ):
                score += 2
            if route.key == "recommendation-trade-plan-preclose-entry" and any(
                token in normalized_query for token in ("\uc804\ub7b5", "\ub9e4\ub9e4", "\ub20c\ub9bc", "trade", "plan")
            ):
                score += 2
            if route.key == "short-term-simulation-replay-public-summary" and any(
                token in normalized_query
                for token in ("simulation", "backtest", "summary api", "replay surface", "\uc2dc\ubbac\ub808\uc774\uc158")
            ):
                score += 3
                if not any(token in normalized_query for token in review_tokens):
                    score += 3
            if route.key == "automation-readiness-long-term-engine" and any(
                token in normalized_query
                for token in (
                    "longterm engine",
                    "rebalance",
                    "execution policy",
                    "next session",
                    "pre live",
                    "full verification",
                    "go no go",
                    "automation",
                    "readiness",
                    "\ub9ac\ubc38\ub7f0\uc2f1",
                    "\uc790\ub3d9\ud654",
                )
            ):
                score += 4
            if route.key == "trading-strategy-review-agent" and not any(
                token in normalized_query for token in review_tokens
            ):
                score -= 3
            scored.append((score, route))
        scored.sort(key=lambda item: item[0], reverse=True)
        best_score, best_route = scored[0]
        if best_score <= 0:
            return self.route_specs["documentation-memory-cleanup"]
        return best_route

    def _route_files(self, route: RouteSpec) -> tuple[str, ...]:
        cached = self._route_file_cache.get(route.key)
        if cached is not None:
            return cached
        collected: list[str] = []
        for entry in (*route.likely_code_entries, *route.auxiliary_entries):
            collected.extend(self._expand_entry(entry))
        deduped = tuple(dict.fromkeys(collected).keys())
        self._route_file_cache[route.key] = deduped
        return deduped

    def _expand_entry(self, entry: str) -> list[str]:
        path = self.project_root / Path(entry)
        if path.is_file():
            return [_relative_posix(path, self.project_root)]
        if path.is_dir():
            results: list[str] = []
            for child in path.rglob("*"):
                if not child.is_file():
                    continue
                if child.suffix.lower() not in _ALLOWED_CODE_EXTENSIONS:
                    continue
                if any(part in _SKIP_DIR_NAMES for part in child.parts):
                    continue
                results.append(_relative_posix(child, self.project_root))
            return sorted(results)
        return []

    def _score_code_files(self, query: str, route: RouteSpec, candidate_paths: Iterable[str]) -> list[tuple[str, float]]:
        query_tokens = _keyword_tokens(query)
        scored: list[tuple[str, float]] = []
        initial_scores: dict[str, float] = {}
        candidate_paths = tuple(candidate_paths)
        for rel_path in candidate_paths:
            score = self._base_file_score(rel_path, query_tokens, route)
            if score > 0:
                initial_scores[rel_path] = score
        anchors = sorted(initial_scores.items(), key=lambda item: item[1], reverse=True)[:5]
        anchor_paths = {path for path, _ in anchors}
        for rel_path in candidate_paths:
            score = initial_scores.get(rel_path, 0.0)
            graph_bonus = self._graph_bonus(rel_path, query_tokens, anchor_paths)
            if rel_path in anchor_paths:
                graph_bonus += 1.0
            total = score + graph_bonus
            if total > 0:
                scored.append((rel_path, total))
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored

    def _base_file_score(self, rel_path: str, query_tokens: set[str], route: RouteSpec) -> float:
        lowered_path = rel_path.casefold()
        path_tokens = _keyword_tokens(rel_path)
        score = 0.0
        for token in query_tokens:
            if token in lowered_path:
                score += 3.0
            elif token in path_tokens:
                score += 2.0
        for alias in _ROUTE_ALIASES.get(route.key, ()):
            alias_lower = alias.casefold()
            if alias_lower and alias_lower in lowered_path:
                score += 1.5
        if rel_path.startswith("ui-shared/"):
            score += 0.7 if route.key in {"web-ui", "short-term-simulation-replay-public-summary"} else 0.0
        if rel_path.startswith("domains/"):
            score += 0.5 if route.key != "web-ui" else 0.0
        if rel_path.startswith("scripts/"):
            score += 0.8 if route.key == "automation-readiness-long-term-engine" else 0.0
        if rel_path in route.likely_code_entries:
            score += 1.0
        return score

    def _imports_for(self, rel_path: str) -> set[str]:
        graph_node = self._graph_nodes.get(rel_path)
        if graph_node:
            return set(graph_node.get("imports", []))
        cached = self._imports_cache.get(rel_path)
        if cached is not None:
            return cached
        path = self.project_root / Path(rel_path)
        imports = _extract_repo_imports(path, self.project_root)
        self._imports_cache[rel_path] = imports
        return imports

    def _graph_bonus(self, rel_path: str, query_tokens: set[str], anchor_paths: set[str]) -> float:
        bonus = 0.0
        graph_node = self._graph_nodes.get(rel_path)
        imports = self._imports_for(rel_path)
        for imported_path in imports:
            if imported_path in anchor_paths:
                bonus += 1.5
        if not graph_node:
            return bonus
        for neighbor_field in ("imported_by", "calls", "called_by"):
            for neighbor_path in graph_node.get(neighbor_field, []):
                if neighbor_path in anchor_paths:
                    bonus += 1.2
        symbol_tokens = {
            token.casefold()
            for token in graph_node.get("symbols", []) + graph_node.get("call_tokens", [])
        }
        bonus += 0.7 * len(symbol_tokens & query_tokens)
        return bonus

    def _score_support_files(
        self,
        query: str,
        route: RouteSpec,
        candidate_paths: Iterable[str],
        anchor_paths: Iterable[str],
        top_k: int,
    ) -> tuple[str, ...]:
        candidate_paths = tuple(candidate_paths)
        candidate_path_set = set(candidate_paths)
        seeded_support_files = tuple(
            path
            for path in self._route_files(route)
            if path in candidate_path_set and not path.endswith("test_wiki_seeded_code_graph_rag.py")
        )
        query_tokens = _keyword_tokens(query)
        anchor_tokens = set()
        anchor_stem_token_sets: list[set[str]] = []
        for anchor in anchor_paths:
            stem_tokens = _keyword_tokens(Path(anchor).stem)
            anchor_tokens.update(stem_tokens)
            anchor_stem_token_sets.append(stem_tokens)
        scored: list[tuple[str, float]] = []
        for rel_path in candidate_paths:
            if rel_path.endswith("test_wiki_seeded_code_graph_rag.py"):
                continue
            score = 0.0
            lowered_path = rel_path.casefold()
            candidate_stem_tokens = _keyword_tokens(Path(rel_path).stem)
            for token in query_tokens | anchor_tokens:
                if token in lowered_path:
                    score += 2.0
            for stem_tokens in anchor_stem_token_sets:
                overlap = candidate_stem_tokens & stem_tokens
                if len(overlap) >= 2:
                    score += 6.0
                elif overlap:
                    score += 2.5
            for alias in _ROUTE_ALIASES.get(route.key, ()):
                alias_lower = alias.casefold()
                if alias_lower in lowered_path:
                    score += 0.7
            try:
                content = (self.project_root / Path(rel_path)).read_text(encoding="utf-8").casefold()
            except UnicodeDecodeError:
                content = ""
            for token in query_tokens:
                if token and token in content:
                    score += 3.0
            for token in anchor_tokens:
                if token and token in content:
                    score += 1.5
            if score > 0:
                scored.append((rel_path, score))
        scored.sort(key=lambda item: (-item[1], item[0]))
        ranked_paths = tuple(path for path, _ in scored)
        return tuple(dict.fromkeys([*seeded_support_files, *ranked_paths]).keys())[:top_k]


def _parse_project_map(path: Path) -> dict[str, RouteSpec]:
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"^### ", text, flags=re.MULTILINE)
    route_specs: dict[str, RouteSpec] = {}
    for section in sections[1:]:
        title_line, _, body = section.partition("\n")
        title = title_line.strip()
        key = _slugify(title)
        read_first_docs = tuple(_extract_paths_from_named_block(body, "Read first"))
        likely_code_entries = tuple(_extract_paths_from_named_block(body, "Likely code"))
        auxiliary_entries = tuple(
            dict.fromkeys(
                [
                    *_extract_paths_from_named_block(body, "Useful review tools"),
                    *_extract_paths_from_named_block(body, "Likely evidence"),
                    *_extract_paths_from_named_block(body, "Operator communication"),
                ]
            ).keys()
        )
        route_specs[key] = RouteSpec(
            key=key,
            title=title,
            read_first_docs=read_first_docs,
            likely_code_entries=likely_code_entries,
            auxiliary_entries=auxiliary_entries,
        )
    return route_specs


def _extract_paths_from_named_block(body: str, heading: str) -> list[str]:
    match = re.search(rf"^{re.escape(heading)}:\s*$", body, flags=re.MULTILINE)
    if not match:
        return []
    start = match.end()
    end_match = re.search(r"^(?:[A-Z][A-Za-z /-]+:|### )", body[start:], flags=re.MULTILINE)
    end = start + end_match.start() if end_match else len(body)
    block = body[start:end]
    return _extract_paths_from_text(block)


def _extract_paths_from_text(text: str) -> list[str]:
    paths: list[str] = []
    for candidate in re.findall(r"`([^`]+)`", text):
        cleaned = candidate.strip()
        if not cleaned:
            continue
        if cleaned.startswith("C:\\"):
            continue
        cleaned = cleaned.split(" ")[0]
        cleaned = cleaned.split(":")[0] if cleaned.startswith("/api/") else cleaned
        cleaned = cleaned.rstrip(".,)")
        if "/" not in cleaned and not cleaned.endswith(".md") and not cleaned.endswith(".json"):
            continue
        if (
            cleaned.startswith(".workbench/")
            or cleaned.startswith("docs/")
            or cleaned.startswith("domains/")
            or cleaned.startswith("platform/")
            or cleaned.startswith("KIWOMWEB/")
            or cleaned.startswith("public-web/")
            or cleaned.startswith("ui-shared/")
            or cleaned.startswith("shared/")
            or cleaned.startswith("tests/")
            or cleaned.startswith("scripts/")
            or cleaned.startswith("config/")
            or cleaned.startswith("project-communication/")
            or cleaned.endswith(".py")
            or cleaned.endswith(".ps1")
            or cleaned.endswith(".tsx")
            or cleaned.endswith(".ts")
            or cleaned.endswith(".json")
            or cleaned.endswith(".html")
        ):
            paths.append(cleaned)
    return list(dict.fromkeys(paths).keys())


def _extract_repo_imports(path: Path, project_root: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return set()
    imports: set[str] = set()
    rel_dir = path.parent
    if path.suffix == ".py":
        for module_name in re.findall(r"^\s*from\s+([a-zA-Z0-9_\.]+)\s+import\s+", text, flags=re.MULTILINE):
            imports.update(_resolve_python_module(module_name, project_root))
        for module_name in re.findall(r"^\s*import\s+([a-zA-Z0-9_\.]+)", text, flags=re.MULTILINE):
            imports.update(_resolve_python_module(module_name, project_root))
    elif path.suffix in {".ts", ".tsx", ".js", ".jsx"}:
        for module_name in re.findall(r"""from\s+['"]([^'"]+)['"]""", text):
            imports.update(_resolve_ts_module(module_name, rel_dir, project_root))
        for module_name in re.findall(r"""import\s+['"]([^'"]+)['"]""", text):
            imports.update(_resolve_ts_module(module_name, rel_dir, project_root))
    return {_relative_posix(item, project_root) for item in imports if item.exists()}


def _resolve_python_module(module_name: str, project_root: Path) -> set[Path]:
    if module_name.startswith("."):
        return set()
    relative = Path(*module_name.split("."))
    candidates = {
        project_root / relative.with_suffix(".py"),
        project_root / relative / "__init__.py",
    }
    return {candidate for candidate in candidates if candidate.exists()}


def _resolve_ts_module(module_name: str, rel_dir: Path, project_root: Path) -> set[Path]:
    if not module_name.startswith("."):
        return set()
    base = (rel_dir / module_name).resolve()
    candidates = set()
    for suffix in (".ts", ".tsx", ".js", ".jsx"):
        candidates.add(base.with_suffix(suffix))
    for index_name in ("index.ts", "index.tsx", "index.js", "index.jsx"):
        candidates.add(base / index_name)
    return {candidate for candidate in candidates if candidate.exists()}


def _relative_posix(path: Path, project_root: Path) -> str:
    return path.relative_to(project_root).as_posix()


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.casefold())
    return cleaned.strip("-")


def _keyword_tokens(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9_]{2,}|[\uac00-\ud7a3]{2,}", text.casefold()))
    expanded = set(tokens)
    for token in list(tokens):
        expanded.update(part for part in token.replace("_", " ").split() if len(part) >= 2)
        expanded.update(_TOKEN_SYNONYMS.get(token, set()))
    return expanded
