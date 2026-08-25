from __future__ import annotations

import re

from shared.models import SymbolMeta


def resolve_rs_group_key(meta: SymbolMeta) -> str:
    """Return a conservative peer identity for RS and group-risk calculations.

    The legacy ``group_key`` is a product-facing category and can be manually
    curated.  It must not silently define statistical peers.  Official
    industry metadata is narrower and deterministic; missing metadata falls
    back to a single-symbol group instead of mixing unrelated companies.
    """

    industry = re.sub(r"\s+", " ", str(meta.industry or "").strip())
    if industry:
        return f"industry:{industry}"
    code = str(meta.code or "").strip().upper()
    return f"unclassified_{code}" if code else "unclassified_unknown"
