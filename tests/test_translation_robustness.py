# pyright: reportPrivateUsage=false
"""Translation files that are edited by hand or by a tool, and what a wrong one must not break."""

from __future__ import annotations

import glob
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alt_rules import ampersand_problem

from unclefarmer import catalog, i18n, paths, stats
from unclefarmer.engine import town
from unclefarmer.engine.botparts.base import Stopped
from unclefarmer.gui import chat


@pytest.fixture(autouse=True)
def english_again() -> Iterator[None]:
    i18n.load("en")
    yield
    i18n.load("en")


DE = {"language": "de", "x-language-name": "Deutsch"}


def merge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str, strings: list[str]) -> str:
    """Write text as lang/de.po, run --strings with these strings in the code, return the new file."""
    monkeypatch.setattr(paths, "LANG", str(tmp_path))

    def extracted(_root: str) -> list[str]:
        return strings
    monkeypatch.setattr(catalog, "extract", extracted)
    (tmp_path / "de.po").write_text(text, encoding="utf-8")
    catalog.write_template(str(tmp_path))
    return (tmp_path / "de.po").read_text(encoding="utf-8")


def compiled(tmp_path: Path) -> dict[str, str]:
    import gettext
    with open(tmp_path / "de" / "LC_MESSAGES" / "unclefarmer.mo", "rb") as f:
        return dict(gettext.GNUTranslations(f)._catalog)  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownArgumentType]


# a translation that was set aside comes back with its string

def test_an_obsolete_translation_returns_when_its_string_comes_back(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = catalog.render_po(DE, [("Ready", "Bereit")], [("Gone", "Weg")])
    text = merge(tmp_path, monkeypatch, first, ["Ready", "Gone"])
    header, entries, obsolete = catalog._parse(text)
    assert dict(entries) == {"Gone": "Weg", "Ready": "Bereit"}
    assert obsolete == []                                   # no second, dead copy left behind
    assert header["x-language-name"] == "Deutsch"
    assert compiled(tmp_path)["Gone"] == "Weg"


def test_an_obsolete_translation_does_not_replace_a_current_one(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = catalog.render_po(DE, [("Ready", "Bereit")], [("Ready", "Fertig")])
    _header, entries, obsolete = catalog._parse(merge(tmp_path, monkeypatch, first, ["Ready"]))
    assert dict(entries) == {"Ready": "Bereit"}
    assert obsolete == []


def test_an_empty_current_entry_takes_the_obsolete_translation(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = catalog.render_po(DE, [("Ready", "")], [("Ready", "Fertig")])
    _header, entries, _obsolete = catalog._parse(merge(tmp_path, monkeypatch, first, ["Ready"]))
    assert dict(entries) == {"Ready": "Fertig"}


# a translation tool's fuzzy flag

FUZZY = """msgid ""
msgstr ""
"Language: de\\n"
"X-Language-Name: Deutsch\\n"

#, fuzzy
msgid "Save"
msgstr "Speichern"

msgid "Ready"
msgstr "Bereit"
"""


def test_a_fuzzy_guess_is_kept_flagged_and_not_compiled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = merge(tmp_path, monkeypatch, FUZZY, ["Save", "Ready"])
    assert '#, fuzzy\nmsgid "Save"\nmsgstr "Speichern"' in text
    assert text.count("fuzzy") == 1
    assert compiled(tmp_path).get("Save") is None             # a guess is not shown to the player
    assert compiled(tmp_path)["Ready"] == "Bereit"
    again = merge(tmp_path, monkeypatch, text, ["Save", "Ready"])    # and it survives the next run
    assert again == text


def test_a_fuzzy_guess_gives_way_to_a_confirmed_translation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = FUZZY.replace("\n\n#, fuzzy", '\n\n#~ msgid "Save"\n#~ msgstr "Sichern"\n\n#, fuzzy')
    text = merge(tmp_path, monkeypatch, first, ["Save", "Ready"])
    assert dict(catalog._parse(text)[1])["Save"] == "Sichern"
    assert "fuzzy" not in text


def test_a_fuzzy_guess_for_a_string_that_is_gone_is_dropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = merge(tmp_path, monkeypatch, FUZZY, ["Ready"])
    assert "Speichern" not in text and "fuzzy" not in text


def test_a_fuzzy_header_is_still_the_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = FUZZY.replace('msgid ""\nmsgstr ""', '#, fuzzy\nmsgid ""\nmsgstr ""', 1)
    header, _entries, _obsolete = catalog._parse(text)
    assert header["x-language-name"] == "Deutsch"
    merge(tmp_path, monkeypatch, text, ["Ready"])
    assert catalog._parse((tmp_path / "de.po").read_text(encoding="utf-8"))[0]["x-language-name"] == "Deutsch"


def test_the_fuzzy_flag_of_an_entry_without_a_blank_line_before_it_belongs_to_that_entry() -> None:
    text = 'msgid "A"\nmsgstr "a"\n#, fuzzy\nmsgid "B"\nmsgstr "b"\n'
    _header, entries, _obsolete = catalog._parse(text)
    assert entries == [("A", "a")]


# a damaged catalog is English, never a crash

def damaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, header: dict[str, str]) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", header, [("Ready", "Bereit")])


@pytest.mark.parametrize("header", [{"content-type": "text/plain; charset=no-such-charset"},
                                    {"plural-forms": "nplurals=x"}])
def test_a_catalog_with_a_damaged_header_is_english_and_not_offered(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, header: dict[str, str]) -> None:
    damaged(tmp_path, monkeypatch, {**DE, **header})
    i18n.load("de")
    assert i18n._("Ready") == "Ready"
    assert i18n.languages() == [("en", "English")]


def test_one_damaged_catalog_does_not_hide_the_good_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    damaged(tmp_path, monkeypatch, {**DE, "content-type": "text/plain; charset=no-such-charset"})
    catalog.compile_catalog(str(tmp_path), "fr", {"language": "fr", "x-language-name": "Français"}, [("Ready", "Prêt")])
    assert i18n.languages() == [("en", "English"), ("fr", "Français")]


# a wrong {name} in a translation where the code formats the text itself

def wrong_placeholders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", DE, [
        ("{n} thrown away", "{nombre} weg"), ("{n} sold", "{n"), ("{n} stored", "{0} drin"),
        ("Shards sold: {n}", "{x} Splitter"), ("couldn't sell {item}: {why}", "{objet} nicht: {why}")])
    i18n.load("de")


def test_the_end_of_run_report_survives_a_wrong_placeholder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    wrong_placeholders(tmp_path, monkeypatch)
    moved = {"thrown": {"Fur": 3}, "sold": {"Fur": 2}, "stored": {"Fur": 1}}
    assert stats._fate("Fur", moved) == "3 thrown away, 2 sold, 1 stored"


def silent(*_a: Any, **_k: Any) -> int:
    raise Stopped("no answer")


def restock_without_answer(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The farm loop's restock against a shop that doesn't answer."""
    from conftest import as_bot, returning, stand_in
    from test_restock_rules import RULE, bot
    b = bot(10, arnebia=50000)
    monkeypatch.setattr(town, "restock_town", stand_in(town.restock_town, returning(1041)))
    monkeypatch.setattr(town, "withdraw", stand_in(town.withdraw, lambda b, item, n: 0))
    monkeypatch.setattr(town, "buy", stand_in(town.buy, silent))
    i18n.load("de")
    assert town.restock(as_bot(b), [RULE]) is True
    return [line for line in b.lines if "no answer" in line]


def test_a_failed_town_trip_is_said_in_english_when_its_translation_is_wrong(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", DE, [("couldn't restock {item}: {why}", "{objet} fehlt: {why}")])
    assert restock_without_answer(monkeypatch) == ["couldn't restock Large Red Potion: no answer"]


def test_a_failed_town_trip_is_said_in_the_translation_when_it_is_right(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", DE, [("couldn't restock {item}: {why}", "{item} fehlt: {why}")])
    assert restock_without_answer(monkeypatch) == ["Large Red Potion fehlt: no answer"]


# the shipped catalogs: every language holds the rules the code relies on

CODES = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(paths.LANG, "*.po")))


def fields(text: str) -> list[str]:
    return sorted(re.findall(r"\{[^{}]*\}", text))


def keeps_the_ampersands(msgid: str, msgstr: str) -> bool:
    """A translation has the same & as its text, with one exception: a text that has one Alt letter may be translated
    with none, for a language in which no letter of the translated words is free on every page the text is on (a
    letterless box is no failure, a letter used twice on a page is; an & can never be added to a text without one)."""
    return msgid.count("&") == msgstr.count("&") or (msgid.count("&") == 1 and msgstr.count("&") == 0)


@pytest.mark.parametrize("msgid, msgstr, fine", [
    ("&Save", "&Speichern", True),
    ("Sa&ve", "Enregistrer", True),                               # no letter of the words is free in that language
    ("Save", "Speichern", True),
    ("Save", "&Speichern", False),                                # a letter cannot be added to a text without one
    ("&Save", "&Spei&chern", False),
    ("&Save && quit", "&Speichern && beenden", True),
    ("Save && quit", "Speichern && beenden", True),               # a visible & is kept
    ("Save && quit", "Speichern und beenden", False),             # ...and never dropped
    ("&Save && quit", "Speichern && beenden", False),             # (only a text with a single & may lose it)
    ("&Save", "Speichern &&", False),                             # a visible & is no letter
])
def test_a_translation_keeps_the_ampersands_of_its_text_or_drops_its_only_letter(
        msgid: str, msgstr: str, fine: bool) -> None:
    assert keeps_the_ampersands(msgid, msgstr) is fine


@pytest.mark.parametrize("code", CODES)
def test_every_shipped_translation_keeps_the_placeholders_and_the_layout(code: str) -> None:
    with open(os.path.join(paths.LANG, code + ".po"), encoding="utf-8") as f:
        header, entries = catalog.parse_po(f.read())
    assert header["x-language-name"]
    bad: list[str] = []
    for msgid, msgstr in entries:
        if not msgstr:
            continue                      # English until someone translates it
        if (fields(msgid) != fields(msgstr)
                or not keeps_the_ampersands(msgid, msgstr)
                or (ampersand_problem(msgstr) and not ampersand_problem(msgid))     # the & must stay a letter
                or msgid.count("\n") != msgstr.count("\n")
                or msgid.count("\t") != msgstr.count("\t")
                or ("\t" in msgid and msgstr.split("\t", 1)[1] != msgid.split("\t", 1)[1])):
            bad.append(msgid)
    assert not bad, bad[:5]


# a shipped .mo is what its .po says

@pytest.mark.parametrize("code", CODES)
def test_every_shipped_mo_is_its_po_compiled(code: str) -> None:
    with open(os.path.join(paths.LANG, code + ".po"), encoding="utf-8") as f:
        header, entries = catalog.parse_po(f.read())
    shipped = os.path.join(paths.LANG, code, "LC_MESSAGES", "unclefarmer.mo")
    with open(shipped, "rb") as f:
        assert f.read() == catalog.mo_bytes(header, entries), "run python -m unclefarmer --strings"


# the 12-hour clock must not depend on the locale wx sets for the process

@pytest.mark.parametrize("hour, minute, text", [(16, 5, "4:05 PM"), (4, 5, "4:05 AM"), (0, 30, "12:30 AM"),
                                                (12, 0, "12:00 PM"), (23, 59, "11:59 PM"), (9, 7, "9:07 AM")])
def test_the_12_hour_time_has_am_or_pm_in_any_locale(
        monkeypatch: pytest.MonkeyPatch, hour: int, minute: int, text: str) -> None:
    when = time.mktime((2026, 12, 17, hour, minute, 0, 0, 0, -1))
    real = time.strftime

    def french(fmt: str, t: time.struct_time) -> str:
        return real(fmt.replace("%p", ""), t)                  # French: %p is ""
    monkeypatch.setattr(chat.time, "strftime", french)
    assert chat.stamp(when, "12") == text
    assert chat.stamp(when, "24") == "%02d:%02d" % (hour, minute)


# more ways to write a wrong field than a wrong name

@pytest.mark.parametrize("wrong", ["{n.real.foo} sold", "{n[0]} sold", "{n.} sold", "{n!x} sold"])
def test_a_translation_with_an_attribute_or_index_field_is_english(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, wrong: str) -> None:
    monkeypatch.setattr(paths, "LANG", str(tmp_path))
    catalog.compile_catalog(str(tmp_path), "de", DE, [("{n} sold", wrong)])
    i18n.load("de")
    assert i18n._("{n} sold", n=3) == "3 sold"


# obsolete entries written without a blank line between them

def test_an_obsolete_entry_glued_to_the_one_before_it_is_kept() -> None:
    text = ('msgid "A"\nmsgstr "a"\n#~ msgid "B"\n#~ msgstr "b"\n#~ msgid "C"\n#~ msgstr "c"\n')
    _header, entries, obsolete = catalog._parse(text)
    assert entries == [("A", "a")]
    assert obsolete == [("B", "b"), ("C", "c")]


def test_a_fuzzy_guess_followed_by_obsolete_lines_without_a_blank_line(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = FUZZY + '#~ msgid "Gone"\n#~ msgstr "Weg"\n'
    out = merge(tmp_path, monkeypatch, text, ["Save", "Ready", "Gone"])
    entries = dict(catalog._parse(out)[1])
    assert entries["Gone"] == "Weg" and entries["Ready"] == "Bereit"
    assert '#, fuzzy\nmsgid "Save"' in out
