from __future__ import annotations
import re
from pathlib import Path
from difflib import SequenceMatcher

MIN_ACCEPT = 0.78
STRONG_ACCEPT = 0.90
SECOND_GAP = 0.12


def normalize_stem(stem: str) -> str:
    s = stem.lower().strip().replace("-", "_").replace(" ", "_")
    s = re.sub(r"__+", "_", s)
    tail_patterns = [
        r'(_)?comment(ed|s)?$', r'(_)?edited$', r'(_)?edit$', r'(_)?modified$',
        r'(_)?review(ed)?$', r'(_)?final$', r'(_)?result$', r'(_)?output$',
        r'(_)?new$', r'(_)?updated?$', r'(_)?fix(ed)?$', r'(_)?patched?$',
        r'(_)?gpt$', r'(_)?chatgpt$', r'(_)?rev\d+$', r'(_)?v\d+$',
        r'(_)?copy$', r'(_)?본$', r'(_)?수정본$'
    ]
    changed = True
    while changed:
        changed = False
        for pat in tail_patterns:
            new_s = re.sub(pat, '', s)
            if new_s != s:
                s = new_s.strip('_ ')
                changed = True
    parts = [p for p in s.split('_') if p]
    noisy = {"gpt", "chatgpt", "edited", "edit", "modified", "review", "reviewed", "final", "result", "output", "new", "fix", "fixed", "patch", "patched"}
    while parts and (parts[-1] in noisy or re.fullmatch(r'v?\d+', parts[-1]) or re.fullmatch(r'[a-z]{1,3}\d*', parts[-1])):
        parts.pop()
    return "_".join(parts)


def common_prefix_ratio(a: str, b: str) -> float:
    size = min(len(a), len(b))
    if size == 0:
        return 0.0
    n = 0
    for i in range(size):
        if a[i] == b[i]:
            n += 1
        else:
            break
    return n / max(len(a), len(b), 1)


def token_overlap_ratio(a: str, b: str) -> float:
    sa = set(x for x in a.split('_') if x)
    sb = set(x for x in b.split('_') if x)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def filename_similarity(src_name: str, target_name: str) -> float:
    src = Path(src_name)
    tgt = Path(target_name)
    if src.suffix.lower() != tgt.suffix.lower():
        return 0.0
    a_raw = src.stem.lower()
    b_raw = tgt.stem.lower()
    a = normalize_stem(a_raw)
    b = normalize_stem(b_raw)
    if not a or not b:
        return 0.0
    raw_ratio = SequenceMatcher(None, a_raw, b_raw).ratio()
    norm_ratio = SequenceMatcher(None, a, b).ratio()
    prefix_ratio = common_prefix_ratio(a, b)
    token_ratio = token_overlap_ratio(a, b)
    return norm_ratio * 0.45 + prefix_ratio * 0.30 + token_ratio * 0.15 + raw_ratio * 0.10


def best_match(src: Path, candidates: list[Path]):
    scored = []
    for c in candidates:
        score = filename_similarity(src.name, c.name)
        scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    best_score, best = scored[0] if scored else (0.0, None)
    second_score = scored[1][0] if len(scored) > 1 else 0.0
    accept = (best_score >= STRONG_ACCEPT) or (best_score >= MIN_ACCEPT and (best_score - second_score) >= SECOND_GAP)
    return {
        "best": best,
        "best_score": best_score,
        "second_score": second_score,
        "accept": accept,
        "scored": scored[:5],
    }
