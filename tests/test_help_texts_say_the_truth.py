"""The help texts say what the code does: the quick guide, the script help, the help for trusted
players and the written guides. Words only: a text that promised something the bot doesn't do is
corrected, and the lists a text gives (the chores, the caves, the commands) are tied to the code's own.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from typing import Any

import pytest

from unclefarmer import messages, paths, settings
from unclefarmer.engine import chores, dungeon, script

wx = pytest.importorskip("wx")

from unclefarmer.gui import common  # noqa: E402
from unclefarmer.gui import main as main_window  # noqa: E402


def guide(name: str) -> str:
    with open(os.path.join(paths.DOCS, name), encoding="utf-8") as f:
        return f.read()


def squashed(text: str) -> str:
    """The text on one line, as a reader sees it (the guides wrap their lines)."""
    return " ".join(text.split())


USER_GUIDE = squashed(guide("USER_GUIDE.md"))
SCRIPTING = guide("SCRIPTING.md")
GAME_GUIDE = squashed(guide("GAME_GUIDE.md"))
QUICK = squashed(main_window.GUIDE)


# ---------------------------------------------------------------- phrases that were false and are gone
def test_the_quick_guide_no_longer_says_what_the_code_does_not_do() -> None:
    for gone in ("Move buttons", "items used up cost", "each stage has its own ticks", "first farming run",
                 "area skills on two or more close together", "shop items at their fixed price"):
        assert gone not in QUICK, gone
    for said in ("Move to", "each pass", "daily stop time", "every plan or script run", "ordered lists of jobs",
                 "Blizzard and Icicle"):
        assert said in QUICK, said


def test_the_guides_no_longer_say_what_the_code_does_not_do() -> None:
    gone = ("Always Sell Gathering Before Going Outside", "Deaths before stopping",
            "Stop after too many deaths", "End the run with the hearthstone", "pet food in Character, Settings",
            "minutes of farming", "turned off on this character", "DETERMINISTIC", "At the start of the first farming run",
            "Bag and supplies → Move to storehouse", "Move buttons", "never goes further than its heal reaches",
            "(never its keys)")
    for name, text in (("USER_GUIDE.md", USER_GUIDE), ("SCRIPTING.md", squashed(SCRIPTING)), ("GAME_GUIDE.md", GAME_GUIDE)):
        for phrase in gone:
            assert phrase not in text, (name, phrase)


def test_the_help_for_trusted_players_is_written_for_the_player() -> None:
    doc = messages.__doc__ or ""
    for jargon in ("agent v15", "`pms`", "Messenger thread", "`pm`", "engine/team.py"):
        assert jargon not in doc, jargon
    assert "Messages, Private messages" in doc
    assert "wait works only once you tick" in squashed(doc)


# ---------------------------------------------------------------- lists tied to the code
def test_the_script_help_lists_every_chore_and_cave() -> None:
    doc = squashed(script.__doc__ or "")
    for name in chores.CHORES:
        assert name in doc, name
    for cave in dungeon.CAVES:
        assert cave in doc, cave


def test_the_script_help_says_lose_xp_loses_again_each_time_the_line_runs() -> None:
    doc = squashed(script.__doc__ or "")
    assert "or until the amount set there is lost - again each time the line runs" in doc
    assert "each time" in squashed(SCRIPTING.split("### Losing experience", 1)[1].split("###", 1)[0])


def test_the_scripting_quick_reference_lists_every_command() -> None:
    quick = SCRIPTING.split("## Quick reference", 1)[1]
    for word in script.COMMANDS:
        if word in ("else", "elif", "end"):
            continue
        assert re.search(r"^\s{4}%s\b" % re.escape(word), quick, re.M), word


def test_the_follow_distance_docs_say_the_real_reach() -> None:
    assert "keeps within its heal's reach minus 1 tile" in USER_GUIDE
    assert "keeps within its heal's reach minus 1 tile" in squashed(SCRIPTING)


def sound_mute_paragraphs(name: str) -> list[str]:
    """The paragraphs of a guide that speak of `sound_mute` or of the Sound Silencer, each on one line (the
    other sections of the guides say "the run ends" for other things, and are not looked at)."""
    return [squashed(part) for part in guide(name).split("\n\n")
            if "sound_mute" in part or "Sound Silencer" in part or "Silencer's" in part]


def test_the_guides_say_a_mute_ends_with_the_script_that_set_it() -> None:
    """The Sound Silencer's list goes back when the script that muted ends, a Before or After step's too - not
    when the whole run does - and the guides say how to mute a whole run."""
    forbidden = ("end of the whole run", "lasts to the end of the run", "until the run ends",
                 "for as long as the run lasts", "when the run ends", "the run's end", "at the end of the run")
    for name in ("SCRIPTING.md", "USER_GUIDE.md"):
        paragraphs = sound_mute_paragraphs(name)
        assert len(paragraphs) >= 3, name
        for paragraph in paragraphs:
            for phrase in forbidden:
                assert phrase not in paragraph, (name, phrase)
    scripting = " ".join(sound_mute_paragraphs("SCRIPTING.md"))
    assert "It lasts to the end of the script that ran it, and then the Silencer's saved list is put back" in scripting
    assert "A saved script used as a Before or After farming step is a script like any other" in scripting
    assert "its mute ends with the step" in scripting and "A mute set by a Before step no longer covers the farm" in scripting
    assert "**Save as script**" in scripting and "One script of the day" in scripting and "Sound Silencer" in scripting
    assert "the end of a script does not put it back" in squashed(SCRIPTING)         # sound_watch
    assert "when the step ends, so the next step and the farming that follows hear it" in " ".join(
        sound_mute_paragraphs("USER_GUIDE.md"))                                         # the Triggers section
    silencer_paragraph = next(p for p in sound_mute_paragraphs("USER_GUIDE.md") if "Saved rules are app-wide" in p)
    assert "for as long as that script runs" in silencer_paragraph and "put back when that step ends" in silencer_paragraph
    assert "One script of the day" in silencer_paragraph and "in when that script ends" in silencer_paragraph


# ---------------------------------------------------------------- the guides quote the labels as they are shown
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


def plain(label: str) -> str:
    return label.replace("&", "")


def label_before(ctrl: Any) -> str:
    label = common.field_label(ctrl)
    assert label is not None
    return plain(label.GetLabel())


def test_the_user_guide_quotes_the_labels_as_they_are_shown(frame: Any) -> None:
    from unclefarmer.engine import xploss
    from unclefarmer.gui import profile
    from unclefarmer.gui.bagmanager import BagManagerDialog
    from unclefarmer.gui.buycollection import BuyCollectionDialog
    from unclefarmer.gui.chores import ChoresDialog
    from unclefarmer.gui.copyfrom import CopyFromDialog
    from unclefarmer.gui.dungeon import DungeonDialog
    from unclefarmer.gui.gathering import GatheringDialog
    # (the text a window shows, the words a guide quotes from its start: a long label is quoted by its beginning)
    shown: list[tuple[str, str]] = []
    character = profile.ProfileDialog(frame, "Hero")
    advanced = profile.AdvancedDialog(frame, "Hero", settings.load_profile("Hero"))
    others: list[Any] = [character, advanced]
    try:
        shown += [(plain(character.death_stop.GetLabel()), "Stop at a death number I choose"),
                  (label_before(character.max_deaths), "Stop at death number"),
                  (plain(character.end_hearth.GetLabel()), "To end on a map without monsters, go home with the "
                                                           "hearthstone first"),
                  (plain(advanced.end_safe.GetLabel()), "End on a map without monsters when the run began in a "
                                                        "dungeon, at an unread place or where monsters spawn"),
                  (plain(character.farm_talents.GetLabel()), "Change the talents for farming"),
                  (plain(character.talents_back.GetLabel()), "Put the usual talents back when the run ends by itself "
                                                             "in a town with a talent master"),
                  (plain(character.farm_medals.GetLabel()), "Change the medals for farming"),
                  (plain(character.medals_back.GetLabel()), "Put the usual medals back on when the run ends by "
                                                            "itself, wherever it ends"),
                  (plain(character.potions_out.GetLabel()), "Stop when the potions run out"),
                  (plain(character.heal_skill.GetLabel()), "Heal with the class's own heal skill")]
        for window, attribute, phrase in (
                (BagManagerDialog(frame, "Hero"), "full_at", "The bag is full at (% of its load"),
                (ChoresDialog(frame, "Hero"), "before", "At the start of every plan or script run, first do the "
                                                         "day's chores not done yet"),
                (GatheringDialog(frame, "Hero", lambda: None), "sell_before_outside",
                 "Always sell the gathering before going outside"),
                (BuyCollectionDialog(frame, "Hero"), "sell_after", "Sell all the bag's collection of the kinds bought to the "
                                                                    "town's buyers when done (except what you keep)")):
            others.append(window)
            control = getattr(window, attribute)
            shown.append((label_before(control) if hasattr(control, "GetMin") else plain(control.GetLabel()), phrase))
        pair = CopyFromDialog(frame, ["A", "B"], [("combat", "Combat")])
        others.append(pair)
        shown.append((label_before(pair.how), "How, for lists and supplies"))
        for mode in xploss.MODE_NAMES[:2]:
            shown.append((mode, mode.split(" (")[0]))
        pet = DungeonDialog(frame, "Hero", lambda: None)
        others.append(pet)
        shown.append((pet.rows["pet_food"][0].GetString(0), "The character's usual pet food"))
        for text, phrase in shown:
            assert text.startswith(phrase), (text, phrase)             # the guide's words are the label's own
            assert phrase in USER_GUIDE, phrase
    finally:
        for window in others:
            window.Destroy()


def test_the_scripting_guide_quotes_the_ending_labels(frame: Any) -> None:
    from unclefarmer.gui import profile
    d = profile.ProfileDialog(frame, "Hero")
    a = profile.AdvancedDialog(frame, "Hero", settings.load_profile("Hero"))
    try:
        for text in (plain(d.end_hearth.GetLabel()), plain(a.end_safe.GetLabel())):
            lead = text.split(" (off:")[0]
            assert lead in squashed(SCRIPTING), lead
    finally:
        d.Destroy()
        a.Destroy()


def test_the_guide_quotes_what_the_bot_answers_to_a_wait_it_may_not_do(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_logout_wait import FakeRun, answers, messenger
    m = messenger(FakeRun(), monkeypatch, allowed=False)
    m.command(5, "Bob", "wait", "")
    refusal = answers(m)[0]
    assert "this character" not in refusal and "Private messages" in refusal
    assert refusal in USER_GUIDE
