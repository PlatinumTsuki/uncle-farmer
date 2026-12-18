"""Every Alt letter is used once on what a player sees at once, in each language of lang/ (the English
check is test_alt_letters.py). A translation picks its own letters, so a letter free in English can be
taken twice in French or Urdu: Alt+letter then reaches one control and leaves the other out of reach.
When this fails after a translation was added or changed, give one of the two labels another letter
(the one after its &) that no other label of the same page uses, and run the strings again
(python -m unclefarmer --strings)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alt_letters import ASSERTION, clash_lines, every_view

from unclefarmer import paths

wx = pytest.importorskip("wx")

CODES = sorted(name[:-3] for name in os.listdir(paths.LANG) if name.endswith(".po"))


@pytest.mark.parametrize("code", CODES)
def test_no_alt_letter_is_used_twice_in_a_language(code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    try:
        found = every_view(code, tmp_path, monkeypatch)
    except ASSERTION as e:
        pytest.skip("no windows here: %s" % e)
    assert len(found) > 80
    assert clash_lines(found) == []
