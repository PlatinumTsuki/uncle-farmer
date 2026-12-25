"""What an Alt letter is, without wx: the one place that says which letter a label gives, so the window
tests (alt_letters.py, alt_survey.py) and the catalog tests read a label the same way.

A label's letter is the character after its first single &, written && for a visible &. Letters are
compared without regard to case. On a Turkish keyboard Alt+i, Alt+İ, Alt+ı and Alt+I are one key or
two neighbouring ones, so all four count as the same letter here: that is the cautious reading (a
page that uses ı and i for two controls is reported even where Windows might tell them apart), and
it costs a different letter in a label only on such a page. An accent is another letter (é is not
e: Windows compares the character that was typed)."""

from __future__ import annotations

TURKISH_I = {"İ": "i", "ı": "i", "I": "i"}       # U+0130, U+0131 and the capital I: one key, as far as Alt goes


def fold(char: str) -> str:
    """The letter a character stands for under Alt: lower case, the Turkish i's together."""
    return TURKISH_I.get(char) or char.lower()


def letter_of(label: str) -> str | None:
    """The letter Alt reaches in a label: the one after the first single &, or None when there is none
    (no &, an & at the end, or an & before a space or a sign: Windows gives those no letter)."""
    text = label.replace("&&", "")
    at = text.find("&")
    if at < 0 or at == len(text) - 1:
        return None
    char = text[at + 1]
    return fold(char) if char.isalnum() else None


def ampersand_problem(label: str) -> str | None:
    """Why a label's & is not a letter, or None when it is fine (no &, or one & before a letter or digit)."""
    text = label.replace("&&", "")
    count = text.count("&")
    if count == 0:
        return None
    if count > 1:
        return "has %d single &s: only the first one is a letter" % count
    at = text.find("&")
    if at == len(text) - 1:
        return "ends with an &, which is no letter"
    if not text[at + 1].isalnum():
        return "has an & before %r, which is no letter (write && for a visible &)" % text[at + 1]
    return None


def free_letters(label: str, used: set[str], most: int = 6) -> list[str]:
    """The letters of a label's own words that none of the labels beside it uses, for a clash message."""
    free: list[str] = []
    for char in label.replace("&&", "").replace("&", ""):
        letter = fold(char)
        if char.isalnum() and letter not in used and letter not in free:
            free.append(letter)
    return free[:most]
