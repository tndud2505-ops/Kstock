from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any


def make_json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): make_json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [make_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [make_json_safe(item) for item in value]
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, str):
        return value.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None or isinstance(value, (bool, int)):
        return value
    try:
        json.dumps(value)
        return value
    except TypeError:
        return str(value)
    return value


def dumps_json_safe(value: Any, **kwargs: Any) -> str:
    return json.dumps(make_json_safe(value), **kwargs)
