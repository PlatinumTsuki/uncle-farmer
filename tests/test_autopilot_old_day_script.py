"""Run, Autopilot: a script of the day written by an older version holds `keyboard:Name` lines, which no
script accepts. Starting the day puts them right and leaves every other line as the player has it."""
from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings
from unclefarmer.engine import autopilot, script
from unclefarmer.engine.plan import script_path

OLD = """# the day of Hero
triggers off

# Before farming
# Apply keyboard profile Hunting
keyboard:Hunting
wait 5
# my own note
farm map=5281 minutes=60

# After farming
on_stop
    # Apply keyboard profile Selling set
    keyboard:Selling set
end
"""


def profile(**kw: Any) -> dict[str, Any]:
    p = dict(settings.PROFILE_DEFAULTS)
    p.update(kw)
    return p


def save(text: str, name: str = "Hero") -> str:
    path = script_path(autopilot.DAY_SCRIPT % name)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return path


def read(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def test_the_old_lines_become_the_script_command_and_the_rest_stays() -> None:
    fixed = autopilot.mended(OLD)
    assert "keyboard_profile Hunting\n" in fixed and "    keyboard_profile 'Selling set'\n" in fixed
    assert "keyboard:" not in fixed
    assert fixed.replace("keyboard_profile Hunting", "keyboard:Hunting").replace(
        "keyboard_profile 'Selling set'", "keyboard:Selling set") == OLD             # nothing else moved
    main, _subs, on_stop = script.parse(fixed)
    assert [n.kind for n in main] == ["triggers", "keyboard_profile", "wait", "farm"]
    assert [n.opts["name"] for n in on_stop] == ["Selling set"]


def test_a_script_that_needs_nothing_is_the_same_text() -> None:
    good = autopilot.mended(OLD)
    assert autopilot.mended(good) == good
    assert autopilot.mended("# keyboard:Hunting is a comment\nfarm\n") == "# keyboard:Hunting is a comment\nfarm\n"
    assert autopilot.mended("") == "" and autopilot.mended("farm") == "farm"


def test_a_line_with_no_name_is_left_for_the_run_to_refuse() -> None:
    assert autopilot.mended("keyboard:\nkeyboard:   \nfarm\n") == "keyboard:\nkeyboard:   \nfarm\n"


def test_the_line_ends_and_odd_names_are_kept() -> None:
    assert autopilot.mended("keyboard:Bob's set\r\nfarm\r\n") == "keyboard_profile 'Bob'\"'\"'s set'\r\nfarm\r\n"
    main, _subs, _stop = script.parse(autopilot.mended("keyboard:Bob's set #2\nfarm\n"))
    assert main[0].opts["name"] == "Bob's set #2"


def test_starting_the_day_repairs_the_script_the_player_already_has() -> None:
    path = save(OLD)
    day = autopilot.item_for(profile(autopilot_how="script"), "Hero", "farm\n")
    assert day == ("script", autopilot.DAY_SCRIPT % "Hero")
    text = read(path)
    assert "# my own note" in text and "keyboard_profile Hunting" in text
    script.parse(text)                                          # a ScriptError here is a day that can't start


def test_a_script_without_the_old_lines_is_not_written_again(monkeypatch: pytest.MonkeyPatch) -> None:
    path = save("# mine\nfarm\n")
    written: list[str] = []

    def write(name: str, _text: str) -> None:
        written.append(name)

    monkeypatch.setattr(autopilot, "_write", write)
    autopilot.item_for(profile(autopilot_how="script"), "Hero", "farm\n")
    assert written == [] and read(path) == "# mine\nfarm\n"


def test_an_unreadable_script_is_left_alone() -> None:
    path = save("")
    with open(path, "wb") as f:
        f.write(b"\xff\xfe\x00keyboard:Hunting\n\x80\x81")
    autopilot.mend_day(autopilot.DAY_SCRIPT % "Hero")
    with open(path, "rb") as f:
        assert f.read() == b"\xff\xfe\x00keyboard:Hunting\n\x80\x81"
