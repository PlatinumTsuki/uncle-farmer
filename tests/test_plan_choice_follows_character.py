"""The Bot tab's plan choice belongs to the character in the selected game: when another character
comes into that game (Switch account), the plan it ran last is proposed, not the old one's."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

import pytest

from test_main_window import FakeRun, Widget, Win
from unclefarmer import settings
from unclefarmer.gui.mainparts import games as games_part

HERO = settings.character_profile("Hero", 7, "S1")
BOB = settings.character_profile("Bob", 9, "S1")
ITEMS = [("plan", "turkey"), ("plan", "wolves"), ("plan", "caves")]
LAST = {"last_runs": {settings.stable_key(HERO): "plan:turkey", settings.stable_key(BOB): "plan:wolves"}}


def reading(name: str, ident: int) -> dict[str, Any]:
    return {"ok": True, "self": {"name": name, "id": ident, "hp": 1, "maxhp": 1}, "map": {"name": "Tulip City"},
            "_server": "S1"}


def ignore(*_args: object) -> None:
    """A stand-in for the background scan, which a test does not run."""


def window(games: Sequence[tuple[int, str | None, str]], **kw: Any) -> Any:
    w: Any = Win(games=cast(Any, list(games)), s=dict(LAST), **kw)
    w.items = list(ITEMS)
    w.what = Widget(0)
    w.auto_scan_async = ignore
    w.update_buttons = lambda: None
    return w


def test_a_character_switched_in_takes_its_own_last_plan_when_the_poll_reads_it() -> None:
    w = window([(1, HERO, "Tulip City")])
    w.pick_last_run()
    assert w.what.selection == 0                          # Hero's turkey
    w.render(1, reading("Bob", 9), {})
    assert w.games[0][1] == BOB and w.what.selection == 1     # Bob's wolves


def test_a_character_switched_in_takes_its_own_last_plan_when_the_game_list_changes(
        monkeypatch: pytest.MonkeyPatch) -> None:
    w = window([(1, HERO, "Tulip City")])
    w.pick_last_run()
    monkeypatch.setattr(games_part, "games", lambda: [(1, BOB, "Tulip City")])
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 1, "live")])
    w.refresh_games()
    assert w.what.selection == 1


def test_the_login_screen_between_two_characters_does_not_lose_the_change(monkeypatch: pytest.MonkeyPatch) -> None:
    w = window([(1, HERO, "Tulip City")])
    w.pick_last_run()
    monkeypatch.setattr(games_part, "agents", lambda: [(9000, 1, "live")])
    monkeypatch.setattr(games_part, "games", lambda: [(1, None, None)])      # Switch account: the login screen
    w.refresh_games()
    assert w.what.selection == 0
    monkeypatch.setattr(games_part, "games", lambda: [(1, BOB, "Tulip City")])
    w.refresh_games()
    assert w.what.selection == 1


def test_a_choice_made_at_the_login_screen_stays_when_the_first_character_comes_in() -> None:
    w = window([(1, None, "")])
    w.pick_last_run()
    w.what.selection = 2                                  # the player chose "caves" before logging in
    w.render(1, reading("Hero", 7), {})
    assert w.games[0][1] == HERO and w.what.selection == 2


def test_the_same_character_reading_again_keeps_the_choice() -> None:
    w = window([(1, HERO, "Tulip City")])
    w.pick_last_run()
    w.what.selection = 2
    w.render(1, reading("Hero", 7), {})
    w.render(1, reading("Hero", 7), {})
    assert w.what.selection == 2


def test_a_name_only_key_completed_with_its_id_keeps_the_choice() -> None:
    w = window([(1, "Hero", "Tulip City")])
    w.pick_last_run()
    w.what.selection = 2
    w.render(1, reading("Hero", 7), {})
    assert w.games[0][1] == HERO and w.what.selection == 2


def test_a_character_with_no_last_plan_keeps_the_list_as_it_is() -> None:
    w = window([(1, HERO, "Tulip City")])
    w.pick_last_run()
    w.render(1, reading("Eve", 11), {})
    assert w.what.selection == 0


def test_a_game_with_a_run_keeps_its_plan_when_the_poll_names_another_character() -> None:
    w = window([(1, HERO, "Tulip City")], runs={1: FakeRun(1)})
    w.pick_last_run()
    w.what.selection = 2
    w.render(1, reading("Bob", 9), {})
    assert w.what.selection == 2
