"""More of what a player typed or wrote by hand staying read: a key typed by hand that the game now has
too follows the game again, and a profile saved with a byte order mark is found by the live key lookup."""
from __future__ import annotations

from typing import Any

from unclefarmer import scan, settings

MOVE = {"up": "w", "down": "s", "left": "a", "right": "d"}
GAME = {"keys": {"sheet_key": "c", "pk_key": "x", "move_keys": MOVE},
        "skill_keys": [{"slot": 1, "page": 1, "key": "y", "skill": "A"}, {"slot": 2, "page": 1, "key": "u", "skill": "B"}]}


def _typed(**values: Any) -> dict[str, Any]:
    p = dict(settings.PROFILE_DEFAULTS)
    p.update(values)
    return p


def test_a_typed_key_the_game_now_has_follows_the_game_again() -> None:
    p = _typed(sheet_key="c", attack_keys=["y", "u"], keys_by_hand=["sheet_key", "attack_keys", "action_menu_key"])
    scan.apply(p, GAME)
    assert p["keys_by_hand"] == ["action_menu_key"]            # the one the game doesn't have stays typed
    scan.apply(p, dict(GAME, keys={"sheet_key": "v"}, skill_keys=[{"slot": 1, "page": 1, "key": "i", "skill": "A"}]))
    assert p["sheet_key"] == "v" and p["attack_keys"] == ["i"]


def test_a_typed_key_that_differs_from_the_game_stays_typed() -> None:
    p = _typed(sheet_key="f9", attack_keys=["z"], keys_by_hand=["sheet_key", "attack_keys"])
    scan.apply(p, GAME)
    scan.apply(p, GAME)
    assert (p["sheet_key"], p["attack_keys"], set(p["keys_by_hand"])) == ("f9", ["z"], {"attack_keys", "sheet_key"})


def test_the_walking_keys_typed_like_the_games_follow_the_game_again() -> None:
    p = _typed(move_keys=dict(MOVE), keys_by_hand=["move_keys"])
    scan.apply(p, GAME)
    assert p["keys_by_hand"] == []


def test_a_scan_without_keys_changes_no_mark() -> None:
    p = _typed(sheet_key="f9", keys_by_hand=["sheet_key"])
    scan.apply(p, {})
    assert p["keys_by_hand"] == ["sheet_key"] and p["sheet_key"] == "f9"


def test_an_unreadable_list_of_marks_is_left_as_it_is() -> None:
    p = _typed(keys_by_hand="sheet_key")
    scan.apply(p, GAME)
    assert p["keys_by_hand"] == "sheet_key" and p["sheet_key"] == "c"


def test_the_live_key_finds_a_profile_saved_with_a_byte_order_mark() -> None:
    key = settings.character_profile("Hero", 7, "S1")
    settings.save_profile(key, dict(settings.PROFILE_DEFAULTS))
    path = settings.profile_path(key)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8-sig") as f:                  # what Notepad does on a save
        f.write(text)
    assert settings.live_profile("Hero", 7) == key
