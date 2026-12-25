"""Every Alt letter is used once on what a player sees at once, in each language of lang/ (the English
check, and what the survey must not miss, is test_alt_letters.py). A translation picks its own letters, so
a letter free in English can be taken twice in French or Urdu: Alt+letter then reaches one control and
leaves the other out of reach.
When this fails after a translation was added or changed, give one of the two labels another letter (the
one after its &) that no other label of the same page uses (the failure lists the letters each label could
take), and run the strings again (python -m unclefarmer --strings). A box may have no letter; a menu entry always
has one. The check boxes and buttons of a language that could have a letter and have none are listed by
test_the_boxes_that_could_have_a_letter_are_listed_in_a_language (a report, it never fails: run it with -n0 -s)."""

from __future__ import annotations

from pathlib import Path

import pytest
from alt_survey import CODES, TRANSLATION_HELP, built_survey, lettering_text, problems, report

pytest.importorskip("wx")


@pytest.mark.parametrize("code", CODES)
def test_no_alt_letter_problem_in_a_language(code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found = built_survey(code, tmp_path, monkeypatch)
    assert len(found.views) > 150                             # the windows were built, not skipped
    bad = problems(found)
    assert not bad, report(bad, TRANSLATION_HELP)


@pytest.mark.parametrize("code", CODES)
def test_the_boxes_that_could_have_a_letter_are_listed_in_a_language(
        code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The boxes and buttons without an Alt letter that have a free one, in this language: printed, never a failure
    (the survey is built once per language, so this costs nothing more).
    uv run pytest tests/test_alt_letters_languages.py -k could_have -n0 -s"""
    text = lettering_text(built_survey(code, tmp_path, monkeypatch))
    print("\n" + text)
    assert text.startswith("Alt letters, %s:" % code)
