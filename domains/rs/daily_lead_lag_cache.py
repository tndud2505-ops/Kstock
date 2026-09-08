"""Disposable daily factor cache; never a profile, freshness or order authority.

Keys cover the exact industry/date inputs and calculation sources, not the
deployment commit or outer recommendation weights. A miss/corrupt entry is
recomputed; completed groups survive interruption of a larger replay build.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from domains.rs.grouping import resolve_rs_group_key
from domains.rs.rs_lead_lag_domain import _prepare_frame, _validate_config
from shared.models import RSGroupResult, RSItem, SymbolMeta
from shared.models.rs_lead_lag import RsLeadLagConfig


DEFAULT_DAILY_SCORE_CACHE_DIR = Path(__file__).resolve().parents[2] / "cache" / "daily_lead_lag"
_SOURCE_ROOT = Path(__file__).resolve().parents[2]
_CALCULATION_SOURCES = (
    "domains/rs/daily_lead_lag_cache.py",
    "domains/rs/daily_lead_lag_score.py",
    "domains/rs/rs_lead_lag_domain.py",
    "domains/rs/grouping.py",
    "shared/models/rs_lead_lag.py",
    "shared/models/rs.py",
    "shared/models/market.py",
)


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def calculation_identity():
    # Normalize line endings for Windows/Linux parity. Unrelated UI/deploy
    # commits do not invalidate factors; any calculation-source change does.
    return _digest({
        "sources": {name: (_SOURCE_ROOT / name).read_text(encoding="utf-8") for name in _CALCULATION_SOURCES},
        "numpy": np.__version__, "pandas": pd.__version__,
    })


class DailyLeadLagCache:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.identity = calculation_identity()
        self.stats = {key: 0 for key in ("reused_groups", "computed_groups", "invalid_entries", "write_errors")}

    def _load(self, path, key, codes, group_key, version):
        try:
            if not path.exists():
                return None
            if path.is_symlink() or path.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("unsafe cache entry")
            envelope = json.loads(path.read_text(encoding="utf-8"))
            body = envelope["result"]
            if envelope["input_key"] != key or envelope["result_sha256"] != _digest(body):
                raise ValueError("cache identity/integrity mismatch")
            if body["group_key"] != group_key or [row["code"] for row in body["items"]] != codes:
                raise ValueError("cache membership mismatch")
            for row in body["items"]:
                score = row["total_score"]
                if (row["rs_scoring_version"] != version
                    or row["group_key"] != group_key
                    or not isinstance(score, (int, float)) or isinstance(score, bool)
                    or not math.isfinite(score) or not 0 <= score <= 100
                    or any(row.get(field) is not None for field in ("rs_gap", "similarity", "rs_value", "leader_rs_value"))):
                    raise ValueError("incompatible cached score")
            group = RSGroupResult(**{**body, "items": [RSItem(**row) for row in body["items"]]})
        except (OSError, ValueError, KeyError, TypeError, UnicodeError):
            self.stats["invalid_entries"] += 1
            return None
        self.stats["reused_groups"] += 1
        return group

    def _save(self, path, key, group):
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            body = asdict(group)
            envelope = {"input_key": key, "result_sha256": _digest(body), "result": body}
            fd, temporary = tempfile.mkstemp(prefix=".daily-score-", suffix=".tmp", dir=path.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(envelope, stream, ensure_ascii=False, sort_keys=True, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError:
            self.stats["write_errors"] += 1
        finally:
            if temporary is not None:
                try:
                    Path(temporary).unlink(missing_ok=True)
                except OSError:
                    pass

    def compute(self, price_map, meta_map, *, as_of_date, config, version, calculate):
        resolved = config or RsLeadLagConfig()
        _validate_config(resolved)
        frames = {}
        groups = {}
        for code, frame in price_map.items():
            copied = frame.copy()
            copied["date"] = pd.to_datetime(copied["date"].astype(str), errors="coerce")
            frames[code] = _prepare_frame(copied, as_of_date)
            meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
            groups.setdefault(resolve_rs_group_key(meta), []).append(code)
        results = []
        for group_key, members in sorted(groups.items()):
            codes = sorted(members)
            # The pure model uses precisely this trailing industry calendar.
            # Older discarded bars must not invalidate a rolling-window reuse.
            calendar = sorted({date for code in codes for date in frames[code].index})[-resolved.minimum_trading_days:]
            cutoff = pd.to_datetime(as_of_date, errors="coerce") if as_of_date is not None else (calendar[-1] if calendar else None)
            session = "undated" if cutoff is None or pd.isna(cutoff) else cutoff.isoformat()
            inputs = []
            for code in codes:
                meta = meta_map.get(code) or SymbolMeta(code=code, name=code)
                values = frames[code].reindex(calendar)
                inputs.append({"code": code, "name": meta.name,
                               "values": [[float(c).hex(), float(v).hex()] for c, v in values.itertuples(index=False, name=None)]})
            key = _digest({"calculation": self.identity, "version": version, "config": asdict(resolved),
                           "session": session, "group": group_key,
                           "calendar": [day.isoformat() for day in calendar], "inputs": inputs})
            path = self.root / key[:2] / f"{key}.json"
            group = self._load(path, key, codes, group_key, version)
            if group is None:
                computed = calculate({code: price_map[code] for code in codes},
                                     {code: meta_map.get(code) or SymbolMeta(code=code, name=code) for code in codes})
                if len(computed) != 1:
                    raise ValueError("daily cache expected one official industry")
                group = computed[0]
                self.stats["computed_groups"] += 1
                self._save(path, key, group)
            results.append(group)
        # Preserve the uncached adapter's whole-batch diagnostic status.
        overall = "ready" if any("ready" in group.notes for group in results) else "insufficient_data"
        for group in results:
            group.notes = [version, overall]
        return results
