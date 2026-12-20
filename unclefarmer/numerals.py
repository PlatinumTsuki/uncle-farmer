"""Whole numbers the player types, in any one script's decimal digits.

A player may type Arabic-Indic or Persian digits as well as 0-9. Only true decimal digits count
(unicodedata.decimal): superscripts such as "²" are digits to str.isdigit() but int() refuses them. A number
written with digits of two different scripts ("1٢") is ambiguous and refused.
"""

from __future__ import annotations

import unicodedata

# a number longer than this is refused unread (int() has a limit of its own on very long digit strings)
LONGEST = 4000


def _script(ch: str) -> str:
    """The script of a decimal digit: its Unicode name without the digit's own word."""
    return unicodedata.name(ch, "").rsplit(" ", 1)[0]


def significant(text: str) -> str:
    """`text` without its leading zeros (of any script)."""
    start = 0
    while start < len(text) and unicodedata.decimal(text[start], None) == 0:
        start += 1
    return text[start:]


def to_int(text: str) -> int | None:
    """The whole number written in `text` (no sign, no spaces), or None when it isn't one. Leading zeros
    do not count toward the length limit."""
    if not text or len(significant(text)) > LONGEST:
        return None
    value = 0
    script = None
    for ch in text:
        digit = unicodedata.decimal(ch, None)
        if digit is None:
            return None
        if script is None:
            script = _script(ch)
        elif _script(ch) != script:
            return None
        value = value * 10 + digit
    return value


def is_number(text: str) -> bool:
    return to_int(text) is not None


def normalize(text: str) -> str:
    """`text` with a number made of true digits turned into 0-9; anything else comes back unchanged."""
    value = to_int(text)
    return text if value is None else str(value)
