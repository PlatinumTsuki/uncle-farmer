"""The check boxes and buttons that were given an Alt letter: the eight channel boxes of the chat settings, the seven
weekdays of a schedule, the potion timing boxes, the boxes of the Pets, Fighting, Team, Gathering and Gem Maker
pages and the Save button of three windows.

The words of a box that is also said or written (a channel's name, a day in a schedule's sentence) must not carry the
letter, so those boxes have a text of their own; these tests pin the two together, in every language, and that every
translation of a lettered text kept its words and has its letter (es and tr keep the English one, as their catalogs
say). The Alt-letter tests (test_alt_letters.py, test_alt_letters_languages.py) say that no letter is used twice."""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from alt_letters import windows
from alt_rules import letter_of
from alt_survey import CODES

from unclefarmer import catalog, chat, i18n, paths, schedule
from unclefarmer.gui import chat as chat_window
from unclefarmer.gui import profile, schedules
from unclefarmer.i18n import _, without_mark

wx = pytest.importorskip("wx")

# every text that got its letter in this lot: the texts a box shows now
LETTERED = (
    "&Add a leftover matching shard for +20% (level 2 and up)", "&Add selected to Saved Sounds",
    "&Always sell the gathering before going outside (stored instead when the Storehouse box above is ticked)",
    "Enable Team Monster H&unting", "&Feed the pet a Rice Roll", "&Friday", "&Gang", "Glo&bal", "&International",
    "&Listen for sounds", "&Look for a chest the game announces on the map", "&Map", "&Monday", "&Nearby", "N&otices",
    "&Private channel", "Saturda&y", "Set the time &between potions myself", "Set the time between &potions myself",
    "Set when to drink &myself", "Set &when to drink myself", "Su&bscribe to Team Hunting", "Su&nday", "Te&am",
    "T&hursday", "T&uesday", "&Wednesday", "&When nothing is killed for a while, try elsewhere, then stop", "Sa&ve",
)
# the languages that may still show the English text for one of them (nobody has translated it yet), with its
# English letter: an empty msgstr is fine there, and so is a translation as soon as somebody writes one
UNTRANSLATED = {"Enable Team Monster H&unting": {"ur", "es", "pt_BR", "tr"},
                "Su&bscribe to Team Hunting": {"tr"}}
# the languages that may translate one of them without any letter, because no letter of the translated words is free
# on its page (the Spanish Team tab uses b, and no other letter of Suscribirse a Team Hunting is free): a permission,
# not a rule: a translation that finds a letter later keeps it, and the Alt-letter tests check it
MAY_HAVE_NO_LETTER = {"Su&bscribe to Team Hunting": {"es"}}
# the texts that are a box's own copy of a text the program also says or writes: (the plain text, the box's text)
COPIES = (("Monday", "&Monday"), ("Tuesday", "T&uesday"), ("Wednesday", "&Wednesday"), ("Thursday", "T&hursday"),
          ("Friday", "&Friday"), ("Saturday", "Saturda&y"), ("Sunday", "Su&nday"), ("Team", "Te&am"), ("Gang", "&Gang"),
          ("Nearby", "&Nearby"), ("Map", "&Map"), ("Global", "Glo&bal"), ("International", "&International"),
          ("Private channel", "&Private channel"), ("Notices", "N&otices"))


@pytest.fixture
def frame() -> Iterator[Any]:
    app = wx.GetApp() or wx.App(False)
    try:
        window = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield window
    window.Destroy()
    app.ProcessPendingEvents()


@pytest.fixture
def language() -> Iterator[Any]:
    """i18n.load(code) for a test, and English again after it."""
    yield i18n.load
    i18n.load("en")


def entries(code: str) -> dict[str, str]:
    with open(os.path.join(paths.LANG, code + ".po"), encoding="utf-8") as f:
        return dict(catalog.parse_po(f.read())[1])


# ------------------------------------------------------------------------ the catalogs
@pytest.mark.parametrize("code", CODES)
def test_every_lettered_text_has_its_translation_with_one_letter(code: str) -> None:
    """A translation of a lettered text keeps its one & before a letter, or has none where no letter is free (the
    catalog tests allow that, and only that); none is missing but the ones nobody has translated yet (an empty
    msgstr shows the English text with its own letter, a translation is welcome as soon as it comes)."""
    found = entries(code)
    for msgid in LETTERED:
        text = found.get(msgid, "")
        not_yet = code in UNTRANSLATED.get(msgid, ())
        if not text:
            assert not_yet, "%s: no translation of %r" % (code, msgid)
        elif "&" not in text:
            assert not_yet or code in MAY_HAVE_NO_LETTER.get(msgid, ()), (code, msgid, text)      # (no letter: why?)
        else:
            assert text.count("&") == msgid.count("&") == 1 and letter_of(text) is not None, (code, msgid, text)


@pytest.mark.parametrize("code", ["es", "tr"])
def test_spanish_and_turkish_keep_the_english_letter(code: str) -> None:
    """USER_GUIDE.md says it: each Alt letter of these two catalogs is the English one, in the word when it has the
    letter and in brackets at the end when it has not ("Lunes (&M)")."""
    found = entries(code)
    for msgid in LETTERED:
        text = found.get(msgid, "")
        if "&" in text:                                 # (not translated yet, or a translation with no letter)
            assert letter_of(text) == letter_of(msgid), (code, msgid, text)


@pytest.mark.parametrize("code", CODES)
def test_a_lettered_copy_says_what_the_plain_text_says(code: str, language: Any) -> None:
    """The box of a channel or a day is a copy of the plain text the program says and writes: the same words in
    every language, so one corrected without the other shows here."""
    language(code)
    for plain, boxed in COPIES:
        assert without_mark(_(boxed)) == _(plain), (code, plain, _(boxed))
        assert "&" not in _(plain)


def test_no_lettered_text_is_built_from_a_name_or_has_a_visible_ampersand() -> None:
    """No & may go into the game's or a player's words: none of these texts has a field, and none writes a real &."""
    assert all("{" not in msgid and "&&" not in msgid and msgid.count("&") == 1 for msgid in LETTERED)
    assert len(set(LETTERED)) == len(LETTERED)


# ------------------------------------------------------------------------ the weekdays
def test_the_weekday_boxes_have_a_letter_each_and_say_the_days(frame: Any) -> None:
    dialog = windows(frame)["new schedule"]()
    try:
        assert len(dialog.days) == len(schedules.DAY_BOXES) == len(schedule.DAY_NAMES) == 7
        assert [box.GetLabelText() for box in dialog.days] == list(schedule.DAY_NAMES)
        letters = [letter_of(box.GetLabel()) for box in dialog.days]
        assert None not in letters and len(set(letters)) == 7
    finally:
        dialog.Destroy()


@pytest.mark.parametrize("code", CODES)
def test_the_schedule_sentence_names_the_days_without_a_letter(code: str, language: Any) -> None:
    language(code)
    plan = {"item": "plan:Wolves", "repeat": schedule.WEEKLY, "days": [0, 4, 6], "time": "06:30"}
    said = schedule.describe_when(plan)
    assert "&" not in said
    assert _("Monday") in said and _("Friday") in said and _("Sunday") in said


# ------------------------------------------------------------------------ the channels
@pytest.mark.parametrize("code", CODES)
def test_the_channel_names_the_chat_says_and_lists_have_no_letter(code: str, language: Any) -> None:
    language(code)
    assert all("&" not in name for _key, name in chat_window.channel_buffers())
    assert all("&" not in chat.channel_name(str(key)) for key in chat.CHANNELS)
    assert all("&" not in _(name) for name in chat.CHANNELS.values())


def test_the_chat_settings_have_a_box_with_a_letter_for_each_channel(frame: Any) -> None:
    dialog = windows(frame)["chat settings"]()
    try:
        names = {key: name for key, name in chat_window.channel_buffers() if key != chat_window.ALL}
        assert {key: box.GetLabelText() for key, box in dialog.checks.items()} == names
        letters = [letter_of(box.GetLabel()) for box in dialog.checks.values()]
        assert None not in letters and len(set(letters)) == len(names) == 8
    finally:
        dialog.Destroy()


def test_a_channel_without_a_lettered_copy_still_has_its_box(frame: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A channel added to the buffers later has no box text of its own yet: its box shows its name, without a letter
    (and the others keep theirs), instead of the window failing to open."""
    real = chat_window.channel_buffers
    monkeypatch.setattr(chat_window, "channel_buffers", lambda: [*real(), ("9", "Weather")])
    dialog = windows(frame)["chat settings"]()
    try:
        assert dialog.checks["9"].GetLabel() == "Weather"
        assert letter_of(dialog.checks["4"].GetLabel()) == "a"
    finally:
        dialog.Destroy()


# ------------------------------------------------------------------------ the potion boxes and the other boxes
def test_the_two_kinds_of_potion_boxes_say_the_same_words_with_their_own_letters() -> None:
    (hp_when, hp_time), (mp_when, mp_time) = profile.POTION_BOXES["hp"], profile.POTION_BOXES["mp"]
    assert hp_when.replace("&", "") == mp_when.replace("&", "") == "Set when to drink myself"
    assert hp_time.replace("&", "") == mp_time.replace("&", "") == "Set the time between potions myself"
    assert len({letter_of(box) for box in (hp_when, hp_time, mp_when, mp_time)}) == 4


def test_each_potion_page_has_four_boxes_with_four_letters(frame: Any) -> None:
    """The Potions page of Advanced settings (HP and MP) and the Pets page and tab (the pet's HP and MP): a page shows
    two kinds, so the letters differ from one kind to the other."""
    for name in ("advanced", "character"):
        dialog = windows(frame)[name]()
        try:
            groups = [dialog.potion_ui] if name == "advanced" else []
            groups.append(dialog.pet_care["potions"])
            for group in groups:
                boxes = [ui[which] for ui in group.values() for which in ("below_on", "gap_on")]
                letters = [letter_of(box.GetLabel()) for box in boxes]
                assert len(boxes) == 4 and None not in letters and len(set(letters)) == 4, (name, letters)
                assert [box.GetLabelText() for box in boxes] == [
                    "Set when to drink myself", "Set the time between potions myself"] * 2
        finally:
            dialog.Destroy()


def test_the_save_button_of_autopilot_bounties_and_the_xp_loser_has_a_letter(frame: Any) -> None:
    """Sa&ve is shared with the transfer window, so a window that gets it must have its letter free in every language:
    the daily chores and the dungeons (French Enregistrer takes i there) and the gathering have a plain Save."""
    for name in ("autopilot", "bounties", "xp loser"):
        dialog = windows(frame)[name]()
        try:
            saves = [child for child in all_children(dialog) if isinstance(child, wx.Button) and child.GetLabelText() == "Save"]
            assert [letter_of(button.GetLabel()) for button in saves] == ["v"], name
        finally:
            dialog.Destroy()


def test_subscribe_to_team_hunting_has_the_letter_b_which_the_other_box_cannot_share(frame: Any) -> None:
    """b is the only letter of the Team tab that is free in the words of both Subscribe to Team Hunting and Return
    Leadership to Original Leader Between Encounters: one letter, one box, so it goes to Subscribe, the box the notice
    the leader sends tells the other players to tick (the Alt-letter tests fail if the two ever share it)."""
    dialog = windows(frame)["character"]()
    try:
        boxes = {box.GetLabelText(): box for box in all_children(dialog) if isinstance(box, wx.CheckBox)}
        assert letter_of(boxes["Subscribe to Team Hunting"].GetLabel()) == "b"
        assert letter_of(boxes["Return Leadership to Original Leader Between Encounters"].GetLabel()) != "b"
        assert letter_of(boxes["Enable Team Monster Hunting"].GetLabel()) == "u"
    finally:
        dialog.Destroy()


def all_children(window: Any) -> Iterator[Any]:
    for child in window.GetChildren():
        yield child
        yield from all_children(child)


def test_a_lettered_box_is_read_without_its_ampersand(frame: Any) -> None:
    """What a screen reader says is the label without its &: wx gives GetLabelText() that way, and the label itself has
    exactly one & (the letter), so the name read is the box's words."""
    seen = 0
    for name in ("new schedule", "chat settings", "gathering", "gem maker", "character", "advanced"):
        dialog = windows(frame)[name]()
        try:
            for child in all_children(dialog):
                if isinstance(child, wx.CheckBox) and child.GetLabel() in LETTERED:
                    assert child.GetLabelText() == child.GetLabel().replace("&", "") and "&" not in child.GetLabelText()
                    seen += 1
        finally:
            dialog.Destroy()
    assert seen >= 20
