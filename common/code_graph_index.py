from __future__ import annotations

import ast
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any


_ALLOWED_CODE_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx"}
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
_TS_KEYWORDS = {
    "if",
    "for",
    "while",
    "switch",
    "catch",
    "return",
    "function",
    "typeof",
    "import",
    "export",
    "new",
    "class",
}


def build_code_graph_index(project_root: Path, candidate_paths: list[str] | None = None) -> dict[str, Any]:
    files = _discover_source_files(project_root, candidate_paths)
    nodes: dict[str, dict[str, Any]] = {}
    symbol_to_files: dict[str, set[str]] = defaultdict(set)
    imported_symbol_targets: dict[str, dict[str, set[str]]] = {}

    for rel_path in files:
        path = project_root / rel_path
        node, imported_symbols = _analyze_file(path, project_root)
        node["path"] = rel_path
        nodes[rel_path] = node
        imported_symbol_targets[rel_path] = imported_symbols
        for symbol in node["symbols"]:
            symbol_to_files[symbol].add(rel_path)

    reverse_imports: dict[str, set[str]] = defaultdict(set)
    reverse_calls: dict[str, set[str]] = defaultdict(set)
    import_edge_count = 0
    call_edge_count = 0

    for rel_path, node in nodes.items():
        for imported_path in node["imports"]:
            reverse_imports[imported_path].add(rel_path)
            import_edge_count += 1

        resolved_calls = _resolve_call_targets(
            rel_path=rel_path,
            call_tokens=node["call_tokens"],
            imported_symbols=imported_symbol_targets[rel_path],
            symbol_to_files=symbol_to_files,
        )
        node["calls"] = sorted(resolved_calls)
        for target in resolved_calls:
            reverse_calls[target].add(rel_path)
            call_edge_count += 1

    for rel_path, node in nodes.items():
        node["imported_by"] = sorted(reverse_imports.get(rel_path, set()))
        node["called_by"] = sorted(reverse_calls.get(rel_path, set()))

    symbol_count = sum(len(node["symbols"]) for node in nodes.values())
    return {
        "summary": {
            "node_count": len(nodes),
            "import_edge_count": import_edge_count,
            "call_edge_count": call_edge_count,
            "symbol_count": symbol_count,
        },
        "nodes": nodes,
    }


def save_code_graph_index(index: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def load_code_graph_index(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _discover_source_files(project_root: Path, candidate_paths: list[str] | None) -> list[str]:
    if candidate_paths:
        paths = []
        for candidate in candidate_paths:
            path = project_root / candidate
            if path.is_file() and path.suffix.lower() in _ALLOWED_CODE_EXTENSIONS:
                paths.append(candidate.replace("\\", "/"))
        return sorted(dict.fromkeys(paths))

    results: list[str] = []
    for current_root, dir_names, file_names in os.walk(
        project_root,
        topdown=True,
        onerror=lambda _error: None,
        followlinks=False,
    ):
        dir_names[:] = sorted(name for name in dir_names if name not in _SKIP_DIR_NAMES)
        root_path = Path(current_root)
        for file_name in file_names:
            path = root_path / file_name
            if path.suffix.lower() not in _ALLOWED_CODE_EXTENSIONS:
                continue
            results.append(path.relative_to(project_root).as_posix())
    return sorted(results)


def _analyze_file(path: Path, project_root: Path) -> tuple[dict[str, Any], dict[str, set[str]]]:
    rel_path = path.relative_to(project_root).as_posix()
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    imported_symbols: dict[str, set[str]] = defaultdict(set)
    if path.suffix == ".py":
        imports, symbols, call_tokens, imported_symbols = _analyze_python_file(text, project_root)
    else:
        imports, symbols, call_tokens, imported_symbols = _analyze_ts_file(text, path.parent, project_root)
    return (
        {
            "language": path.suffix.lstrip("."),
            "imports": sorted(imports),
            "symbols": sorted(symbols),
            "call_tokens": sorted(call_tokens),
            "imported_by": [],
            "calls": [],
            "called_by": [],
        },
        imported_symbols,
    )


def _analyze_python_file(text: str, project_root: Path) -> tuple[set[str], set[str], set[str], dict[str, set[str]]]:
    imports: set[str] = set()
    symbols: set[str] = set()
    call_tokens: set[str] = set()
    imported_symbols: dict[str, set[str]] = defaultdict(set)

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return _fallback_python_analysis(text, project_root)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                resolved = _resolve_python_module(alias.name, project_root)
                imports.update(resolved)
                if resolved:
                    imported_symbols[(alias.asname or alias.name.split(".")[-1])].update(resolved)
        elif isinstance(node, ast.ImportFrom):
            module_name = node.module or ""
            resolved = _resolve_python_module(module_name, project_root)
            imports.update(resolved)
            for alias in node.names:
                imported_symbols[(alias.asname or alias.name)].update(resolved)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
        elif isinstance(node, ast.Call):
            token = _python_call_token(node.func)
            if token:
                call_tokens.add(token)

    return imports, symbols, call_tokens, imported_symbols


def _fallback_python_analysis(text: str, project_root: Path) -> tuple[set[str], set[str], set[str], dict[str, set[str]]]:
    imports: set[str] = set()
    symbols: set[str] = set()
    call_tokens: set[str] = set()
    imported_symbols: dict[str, set[str]] = defaultdict(set)

    for module_name in re.findall(r"^\s*from\s+([a-zA-Z0-9_\.]+)\s+import\s+([a-zA-Z0-9_,\s]+)", text, flags=re.MULTILINE):
        resolved = _resolve_python_module(module_name[0], project_root)
        imports.update(resolved)
        for raw_symbol in module_name[1].split(","):
            symbol = raw_symbol.strip().split(" as ")[-1].strip()
            if symbol:
                imported_symbols[symbol].update(resolved)
    for module_name in re.findall(r"^\s*import\s+([a-zA-Z0-9_\.]+)", text, flags=re.MULTILINE):
        resolved = _resolve_python_module(module_name, project_root)
        imports.update(resolved)
        if resolved:
            imported_symbols[module_name.split(".")[-1]].update(resolved)
    for symbol in re.findall(r"^\s*(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", text, flags=re.MULTILINE):
        symbols.add(symbol)
    for token in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", text):
        if token not in {"if", "for", "while", "return", "def", "class", "print"}:
            call_tokens.add(token)
    return imports, symbols, call_tokens, imported_symbols


def _python_call_token(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _analyze_ts_file(
    text: str,
    base_dir: Path,
    project_root: Path,
) -> tuple[set[str], set[str], set[str], dict[str, set[str]]]:
    imports: set[str] = set()
    symbols: set[str] = set()
    call_tokens: set[str] = set()
    imported_symbols: dict[str, set[str]] = defaultdict(set)

    for clause, module_name in re.findall(r"""import\s+(.+?)\s+from\s+['"]([^'"]+)['"]""", text):
        resolved = _resolve_ts_module(module_name, base_dir, project_root)
        imports.update(resolved)
        for symbol in _extract_ts_imported_symbols(clause):
            imported_symbols[symbol].update(resolved)

    for module_name in re.findall(r"""import\s+['"]([^'"]+)['"]""", text):
        imports.update(_resolve_ts_module(module_name, base_dir, project_root))

    symbol_patterns = (
        r"\b(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(",
        r"\b(?:export\s+)?class\s+([A-Za-z_][A-Za-z0-9_]*)\b",
        r"\b(?:export\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?\(",
        r"\b(?:export\s+)?const\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:async\s*)?[A-Za-z_][A-Za-z0-9_]*\s*=>",
    )
    for pattern in symbol_patterns:
        symbols.update(re.findall(pattern, text))

    for token in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", text):
        if token not in _TS_KEYWORDS:
            call_tokens.add(token)

    return imports, symbols, call_tokens, imported_symbols


def _extract_ts_imported_symbols(clause: str) -> set[str]:
    symbols: set[str] = set()
    clause = clause.strip()
    if not clause:
        return symbols
    if clause.startswith("* as "):
        symbols.add(clause.split()[-1].strip())
        return symbols
    if "," in clause:
        first, rest = clause.split(",", 1)
        first = first.strip()
        if first:
            symbols.add(first)
        clause = rest.strip()
    elif not clause.startswith("{"):
        symbols.add(clause)
        return symbols
    if clause.startswith("{") and clause.endswith("}"):
        inner = clause[1:-1]
        for raw in inner.split(","):
            item = raw.strip()
            if not item:
                continue
            if " as " in item:
                _, alias = item.split(" as ", 1)
                symbols.add(alias.strip())
            else:
                symbols.add(item)
    return symbols


def _resolve_call_targets(
    *,
    rel_path: str,
    call_tokens: list[str],
    imported_symbols: dict[str, set[str]],
    symbol_to_files: dict[str, set[str]],
) -> set[str]:
    resolved: set[str] = set()
    for token in call_tokens:
        if token in imported_symbols:
            resolved.update(imported_symbols[token])
            continue
        candidates = symbol_to_files.get(token, set())
        if len(candidates) == 1:
            candidate = next(iter(candidates))
            if candidate != rel_path:
                resolved.add(candidate)
    resolved.discard(rel_path)
    return resolved


def _resolve_python_module(module_name: str, project_root: Path) -> set[str]:
    if not module_name or module_name.startswith("."):
        return set()
    relative = Path(*module_name.split("."))
    candidates = (
        project_root / relative.with_suffix(".py"),
        project_root / relative / "__init__.py",
    )
    return {
        candidate.relative_to(project_root).as_posix()
        for candidate in candidates
        if candidate.exists()
    }


def _resolve_ts_module(module_name: str, base_dir: Path, project_root: Path) -> set[str]:
    if not module_name.startswith("."):
        return set()
    base = (base_dir / module_name).resolve()
    candidates = set()
    for suffix in (".ts", ".tsx", ".js", ".jsx"):
        candidates.add(base.with_suffix(suffix))
    for index_name in ("index.ts", "index.tsx", "index.js", "index.jsx"):
        candidates.add(base / index_name)
    return {
        candidate.relative_to(project_root).as_posix()
        for candidate in candidates
        if candidate.exists()
    }
