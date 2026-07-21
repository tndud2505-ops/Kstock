from __future__ import annotations

from dataclasses import dataclass

from shared.models import SymbolMeta


@dataclass
class UniverseOptions:
    include_base: bool = True
    include_positions: bool = True
    include_watchlist: bool = True
    include_top_value: bool = False
    include_events: bool = False
    max_symbols: int = 1200


class UniverseService:
    def __init__(self, default_universe: list[SymbolMeta], default_meta_map: dict[str, SymbolMeta]) -> None:
        self._default_universe = list(default_universe)
        self._default_meta_map = dict(default_meta_map)

    def build_universe(
        self,
        *,
        options: UniverseOptions,
        position_codes: list[str],
        watchlist_codes: list[str],
        top_value_codes: list[str] | None = None,
        event_codes: list[str] | None = None,
        manual_codes: list[str] | None = None,
    ) -> tuple[list[SymbolMeta], dict[str, int]]:
        merged: list[str] = []

        def _add_codes(codes: list[str]) -> None:
            for code in codes:
                code_u = str(code or "").strip().upper()
                if code_u and code_u not in merged:
                    merged.append(code_u)

        if options.include_base:
            _add_codes([m.code for m in self._default_universe])
        base_count = len(merged)

        if options.include_positions:
            _add_codes(position_codes)
        position_count = len([c for c in merged if c in {x.upper() for x in position_codes}])

        if options.include_watchlist:
            _add_codes(watchlist_codes)
        watchlist_count = len([c for c in merged if c in {x.upper() for x in watchlist_codes}])

        top_added = 0
        if options.include_top_value:
            before = len(merged)
            _add_codes(top_value_codes or [])
            top_added = len(merged) - before

        event_added = 0
        if options.include_events:
            before = len(merged)
            _add_codes(event_codes or [])
            event_added = len(merged) - before

        _add_codes(manual_codes or [])

        limited = merged[: max(1, int(options.max_symbols))]
        metas: list[SymbolMeta] = []
        for code in limited:
            meta = self._default_meta_map.get(code)
            if meta is None:
                meta = SymbolMeta(code=code, name="", group_key=None)
            metas.append(meta)

        stats = {
            "base": base_count,
            "positions": position_count,
            "watchlist": watchlist_count,
            "top_value_added": top_added,
            "event_added": event_added,
            "final": len(metas),
        }
        return metas, stats
