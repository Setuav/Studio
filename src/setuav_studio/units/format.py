"""Number formatting for values shown in display units."""

from __future__ import annotations

import math
from typing import Any


def format_engineering_value(val: Any, decimals: int | None = 2) -> str:
    """Cleanly formats numbers removing floating-point noise and keeping engineering precision."""
    if val is None or val == "":
        return ""
    try:
        f_val = float(val)
    except (ValueError, TypeError):
        return str(val)

    if not math.isfinite(f_val):
        return str(f_val)

    effective_decimals = 2 if decimals is None else decimals
    rounded = round(f_val, effective_decimals)
    if rounded == 0.0:
        return "0" if effective_decimals == 0 else "0.0"
    if effective_decimals == 0:
        return str(int(rounded))
    formatted = f"{rounded:.{effective_decimals}f}".rstrip("0")
    if formatted.endswith("."):
        formatted += "0"
    return formatted


#: The significant digits a computed value can be shown with; the last is all of them.
RESULT_DIGITS = (4, 5, 6, 15)
DEFAULT_RESULT_DIGITS = 5

# A computed value this small is what floating-point arithmetic leaves of zero.
_NOISE = 1e-12


def format_significant(value: Any, digits: int) -> str:
    """``value`` with ``digits`` significant digits, e.g. ``"0.017626"`` and ``"17.343"``
    for five. A number with more digits before its point keeps them all."""
    if isinstance(value, bool) or not isinstance(value, float):
        return str(value)
    if abs(value) < _NOISE:
        return "0"
    text = f"{value:.{digits}g}"
    return f"{value:.0f}" if "e+" in text else text


__all__ = [
    "DEFAULT_RESULT_DIGITS",
    "RESULT_DIGITS",
    "format_engineering_value",
    "format_significant",
]
