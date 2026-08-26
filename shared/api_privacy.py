from __future__ import annotations

import re
from typing import Any


_ACCOUNT_NUMBER_PATTERN = re.compile(r"(?<!\d)(?:\d[ -]?){7,}\d(?!\d)")


def mask_account_number(value: Any) -> Any:
    text = str(value or "").strip()
    if not text:
        return value
    visible = text[-4:] if len(text) > 4 else ""
    return ("*" * max(4, len(text) - len(visible))) + visible


def _mask_account_text(value: Any, *, force: bool = False) -> Any:
    if not isinstance(value, str):
        return mask_account_number(value)
    text = value.strip()
    if not text:
        return value
    matches = list(_ACCOUNT_NUMBER_PATTERN.finditer(value))
    if not matches:
        return mask_account_number(value) if force else value
    result = value
    for match in reversed(matches):
        digits = "".join(character for character in match.group(0) if character.isdigit())
        masked = str(mask_account_number(digits))
        result = result[: match.start()] + masked + result[match.end() :]
    return result


def _mask_partial_account_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) < 4:
        return value
    visible = digits[-4:]
    star_count = max(4, value.count("*"), len(digits) - 4)
    return ("*" * star_count) + visible


def mask_order_account_numbers(value: Any, *, _account_context: str = "") -> Any:
    """Return an API-safe copy with account-number fields recursively masked."""
    if isinstance(value, list):
        if _account_context == "accounts":
            return [
                _mask_account_text(item, force=True)
                if not isinstance(item, (dict, list))
                else mask_order_account_numbers(item, _account_context="accounts")
                for item in value
            ]
        return [
            mask_order_account_numbers(item, _account_context=_account_context)
            for item in value
        ]
    if not isinstance(value, dict):
        if _account_context in {"accounts", "account_option"}:
            return _mask_account_text(value, force=True)
        return value
    masked: dict[str, Any] = {}
    for key, item in value.items():
        normalized_key = str(key).strip().lower()
        if (
            normalized_key == "account_no"
            or normalized_key.endswith("_account_no")
            or normalized_key == "account_hint"
        ):
            masked[key] = _mask_account_text(item, force=True)
        elif normalized_key == "accounts":
            masked[key] = mask_order_account_numbers(item, _account_context="accounts")
        elif normalized_key == "account_options":
            masked[key] = mask_order_account_numbers(item, _account_context="account_option")
        elif _account_context == "account_option" and normalized_key in {"value", "label", "masked"}:
            masked[key] = (
                _mask_partial_account_value(item)
                if normalized_key == "masked"
                else _mask_account_text(item, force=normalized_key == "value")
            )
        else:
            masked[key] = mask_order_account_numbers(item)
    return masked
