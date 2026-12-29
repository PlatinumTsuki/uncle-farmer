"""Who the turret spares in our gang's area (engine/turretspare.py), by the page's "Who to spare": each
choice, a list that can't be read, namesakes on another server, check only and the shot said at once."""

from __future__ import annotations

import os
from typing import Any

import pytest
from conftest import as_bot, failing, raising_with, returning
from test_chores import Game, cfg
from test_chores import world as world     # the pretend world's fixture
from test_turretfire import Turrets, fire_cfg

from unclefarmer import jsonio, paths, settings
from unclefarmer.engine import chores, turretfire as tf, turretspare


def row(name: str, pid: int) -> str:
    return "%s;%d; can be bombarded; Mage;male ; level 16; Foreign player" % (name, pid)


def profile(name: str, pid: int | None = None, server: str = "") -> None:
    """A character with a profile on this computer."""
    key = settings.character_profile(name, pid, server)
    settings.save_profile(key, settings.load_profile(key))


def trust(*entries: str) -> None:
    settings.update_app({"pm_trusted": list(entries)})


def own_cfg(who: str | None = None, **over: Any) -> dict[str, Any]:
    chosen = {"fire_spare_who": who} if who else {}
    return cfg(**{"fire": True, "fire_turrets": [67], "fire_aim": "own", **chosen, **over})


def area(world: type[Game], *players: str) -> Turrets:
    t = Turrets(world, ours=[67], keeps=[67], area=list(players))
    t.g.profile_key = settings.character_profile("Hero", 1, "S1")      # type: ignore[attr-defined]
    return t


KEY = settings.character_profile("Hero", 1, "S1")       # what the chores are kept under in these tests


def crowd(world: type[Game]) -> Turrets:
    """Everyone close to us, then a stranger: a typed name, another character of ours, a trusted
    player, a friend and a team member."""
    t = area(world, row("Typed", 10), row("Alt", 20), row("Kim", 30), row("Pal", 44), row("Mate", 50),
             row("Stranger", 60))
    profile("Alt", 20, "S1")
    trust("Kim@S1")
    t.team = [("Hero", 1), ("Mate", 50)]
    return t


# ---------------------------------------------------------------------------------------- each choice
@pytest.mark.parametrize("who,shot", [(None, "Stranger"), ("everyone", "Stranger"), ("trusted", "Pal"),
                                      ("friends", "Kim"), ("names", "Alt")])
def test_each_choice_spares_its_own(world: type[Game], who: str | None, shot: str) -> None:
    t = crowd(world)
    out = chores.run(as_bot(t.g), own_cfg(who, fire_spare=["typed"]))
    assert t.fired == {67: shot} and out[0][1] == "turret 67: fired at %s at the lake" % shot, out


@pytest.mark.parametrize("who", tf.WHO)
def test_the_typed_names_are_spared_whatever_the_choice(world: type[Game], who: str) -> None:
    t = area(world, row("Typed", 10))
    out = chores.run(as_bot(t.g), own_cfg(who, fire_spare=["Typed"]))
    assert t.fired == {} and "nobody at the lake can be shot now" in out[0][1], out


def test_check_only_names_who_would_be_shot_and_fires_nothing(world: type[Game]) -> None:
    t = crowd(world)
    out = chores.run(as_bot(t.g), own_cfg(fire_spare=["Typed"]), check_only=True)
    assert t.fired == {} and out[0][1] == "turret 67: would shoot Stranger at the lake", out
    assert "Confirm" not in t.g.chosen and tf.fired_today(KEY) == {} and tf.tries_today(KEY) == {}


def test_only_the_names_typed_reads_no_list_at_all(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    t = area(world, row("Alt", 20))
    monkeypatch.setattr(settings, "profiles", failing("the profiles aren't needed"))
    monkeypatch.setattr(settings, "load_app_strict", failing("the trusted players aren't needed"))
    chores.run(as_bot(t.g), own_cfg("names"))
    assert t.fired == {67: "Alt"} and t.opened == 0


def test_other_gangs_highlands_read_no_list_at_all(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    monkeypatch.setattr(settings, "profiles", failing("the profiles aren't needed"))
    chores.run(as_bot(t.g), fire_cfg(fire_spare_who="everyone"))
    assert t.fired == {80: "7 crystal turret"} and t.opened == 0


def test_the_choice_defaults_to_everyone_and_changing_it_tries_again() -> None:
    assert chores.DEFAULTS["fire_spare_who"] == "everyone"
    assert tf.settings_of({}).who == "everyone" and tf.settings_of({"fire_spare_who": "nobody"}).who == "everyone"
    base = own_cfg()
    for who in ("trusted", "friends", "names"):
        assert tf.firing_settings(base) != tf.firing_settings(own_cfg(who)), who


def test_in_no_team_the_others_are_still_spared(world: type[Game]) -> None:
    t = area(world, row("Pal", 44), row("Stranger", 60))
    chores.run(as_bot(t.g), own_cfg())
    assert t.fired == {67: "Stranger"} and "Wolves team" not in t.g.chosen


def test_a_friend_and_a_team_member_are_known_by_id_too(world: type[Game]) -> None:
    t = area(world, row("Renamed", 44), row("Other", 50), row("Stranger", 60))
    t.team = [("Hero", 1), ("Mate", 50)]
    chores.run(as_bot(t.g), own_cfg())
    assert t.fired == {67: "Stranger"}


# ---------------------------------------------------------------------------------------- my other characters
def spared(world: type[Game], who: str, name: str, pid: int, server: str = "S1") -> bool:
    t = area(world)
    t.g.profile_key = settings.character_profile("Hero", 1, server)    # type: ignore[attr-defined]
    return turretspare.close_to_us(as_bot(t.g), who)(name, pid)


def test_a_namesake_on_another_server_isnt_one_of_my_characters(world: type[Game]) -> None:
    profile("Alt", 20, "S2")
    assert not spared(world, "trusted", "Alt", 9)            # its namesake here: another id
    assert not spared(world, "trusted", "Alt", 20)           # the same id, but that one plays on S2
    assert spared(world, "trusted", "Alt", 20, server="S2")


def test_my_character_is_known_by_its_id_whatever_its_name(world: type[Game]) -> None:
    profile("Alt", 20, "S1")
    assert spared(world, "friends", "Renamed", 20) and not spared(world, "friends", "Alt", 21)


def test_a_profile_without_a_server_or_an_unknown_server_of_ours_matches_the_id(world: type[Game]) -> None:
    profile("Alt", 20)
    profile("Other", 30, "S2")
    assert spared(world, "trusted", "Alt", 20) and spared(world, "trusted", "Other", 30, server="")


def test_only_a_profile_without_an_id_is_matched_by_name(world: type[Game]) -> None:
    profile("Old Hand")
    profile("Alt", 20, "S1")
    assert spared(world, "trusted", "old hand", 9) and not spared(world, "trusted", "Alt", 9)


def test_a_profile_whose_inside_is_broken_is_known_by_its_file_name(world: type[Game]) -> None:
    with open(os.path.join(paths.PROFILES, "Alt--S1--20.json"), "w", encoding="utf-8") as f:
        f.write("{broken")
    assert spared(world, "trusted", "Alt", 20) and not spared(world, "trusted", "Alt", 20, server="S2")


def test_a_trusted_entry_of_another_server_spares_only_when_ours_is_unknown(world: type[Game]) -> None:
    trust("Kim@S2", "77@S2", "Lee")
    assert not spared(world, "trusted", "Kim", 9) and not spared(world, "trusted", "Sam", 77)
    assert spared(world, "trusted", "lee", 9)
    assert spared(world, "trusted", "Kim", 9, server="") and spared(world, "trusted", "Sam", 77, server="")


def test_strict_profiles_say_so_when_one_cant_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    profile("Alt", 20, "S1")
    real = jsonio.read
    busy = ["Alt", "_locked"]

    def locked(path: str, *args: Any) -> Any:
        if os.path.basename(path).startswith(tuple(busy)):
            raise PermissionError("in use")
        return real(path, *args)
    with open(os.path.join(paths.PROFILES, "_locked.json"), "w", encoding="utf-8") as f:
        f.write("{}")
    monkeypatch.setattr(settings.json, "read", locked)
    assert settings.profiles() == ["Alt--S1--20"]            # listed by its file, the bot's own file left out
    with pytest.raises(PermissionError):
        settings.profiles(strict=True)
    busy.remove("Alt")                                        # a locked file of the bot's own is no character
    assert settings.profiles(strict=True) == [settings.character_profile("Alt", 20, "S1")]


# ---------------------------------------------------------------------------------------- a list that can't be read
def no_profiles(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "profiles", raising_with(PermissionError("in use")))


def no_trusted(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "load_app_strict", raising_with(OSError("in use")))


def no_action_menu(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    t.g.key = returning(None)                                   # type: ignore[attr-defined]


def no_friends(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    t.friends = []
    t.g.pages["friends"] = [("Please wait", None)]              # the list didn't come


def no_members(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    t.team = [("Hero", 1)]
    t.g.pages["members"] = [("Please wait", None)]


def no_team_row(t: Turrets, monkeypatch: pytest.MonkeyPatch) -> None:
    t.g.pages["action"] = [("Action menu; lag 120", None), ("friends", "friends")]


UNREADABLE = {
    no_profiles: "character profiles can't be read",
    no_trusted: "the trusted players can't be read",
    no_action_menu: "the game showed no friends list",
    no_friends: "the game showed no friends list",
    no_members: "our team's member list can't be read",
    no_team_row: "our team's member list can't be read",
}


@pytest.mark.parametrize("broken", list(UNREADABLE), ids=lambda f: f.__name__)
def test_a_list_that_cant_be_read_fires_nothing_and_isnt_a_try(world: type[Game], broken: Any,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    t = area(world, row("Stranger", 60))
    broken(t, monkeypatch)
    for _run in range(tf.MOST_TRIES + 1):
        out = chores.run(as_bot(t.g), own_cfg())
        assert t.fired == {} and out[0][1].startswith("turret 67: not fired, "), out
        assert UNREADABLE[broken] in out[0][1], out
    assert "Fire" not in t.g.chosen and "Confirm" not in t.g.chosen
    assert tf.tries_today(KEY) == {} and tf.fired_today(KEY) == {}
    assert "firing" in chores.due(KEY, own_cfg())


@pytest.mark.parametrize("who,broken", [("names", no_friends), ("trusted", no_friends), ("trusted", no_members),
                                        ("friends", no_members), ("friends", no_trusted)])
def test_a_list_the_choice_doesnt_need_stops_nothing(world: type[Game], who: str, broken: Any,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    t = area(world, row("Stranger", 60))
    broken(t, monkeypatch)
    out = chores.run(as_bot(t.g), own_cfg(who))
    assert t.fired == {67: "Stranger"}, out


def test_a_friends_list_that_comes_the_third_time_is_read(world: type[Game]) -> None:
    t = area(world, row("Pal", 44), row("Stranger", 60))
    asked: list[int] = []

    def slow(g: Game) -> list[tuple[str, Any]]:
        return t.friends_page(g) if len(asked) >= turretspare.ASKS else []

    def action(g: Game) -> list[tuple[str, Any]]:
        def friends(g: Game) -> str:
            asked.append(1)
            return "friends"
        return [("Action menu; lag 120", None), ("Create a team", None), ("friends", friends)]
    t.g.pages.update(friends=slow, action=action)
    chores.run(as_bot(t.g), own_cfg("friends"))
    assert len(asked) == turretspare.ASKS and t.fired == {67: "Stranger"}


def test_a_character_with_no_friends_still_fires(world: type[Game]) -> None:
    t = area(world, row("Stranger", 60))
    t.friends = []                                              # the game says "No friends yet"
    chores.run(as_bot(t.g), own_cfg("friends"))
    assert t.fired == {67: "Stranger"}


# ---------------------------------------------------------------------------------------- said at once
def spoken(g: Game) -> list[str]:
    said: list[str] = []
    plain = g.log

    def log(line: str, speak: bool = False) -> None:
        plain(line, speak)
        if speak:
            said.append(line)
    g.log = log                                                  # type: ignore[method-assign]
    return said


@pytest.mark.parametrize("who", tf.WHO)
def test_a_player_hit_is_said_at_once(world: type[Game], who: str) -> None:
    t = area(world, row("Stranger", 60))
    said = spoken(t.g)
    chores.run(as_bot(t.g), own_cfg(who))
    assert said[0] == "turret 67: fired at Stranger at the lake" and said[-1].startswith("daily chores finished")


def test_a_shot_the_game_doesnt_confirm_is_said_at_once_too(world: type[Game]) -> None:
    t = area(world, row("Stranger", 60))
    t.tell = lambda line: None                                   # no chat line comes
    said = spoken(t.g)
    chores.run(as_bot(t.g), own_cfg())
    assert said[0] == "turret 67: shot at Stranger at the lake, but the game didn't confirm it"


def test_a_stop_right_after_confirm_still_says_who_was_shot_at(world: type[Game]) -> None:
    t = area(world, row("Stranger", 60))
    said = spoken(t.g)
    t.tell = lambda line: None

    def sleep(s: float) -> None:
        if "Confirm" in t.g.chosen:
            t.g.stop_event.set()
            raise chores.Stopped("stopped by you")
        t.g.clock.now += s
    t.g.sleep = sleep                                            # type: ignore[method-assign]
    with pytest.raises(chores.Stopped):
        chores.run(as_bot(t.g), own_cfg())
    assert said[0] == "turret 67: shot at Stranger at the lake, but the game didn't confirm it"


# ---------------------------------------------------------------------------------------- the window
def test_the_window_offers_the_four_choices_and_saves_one() -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import chores as gui
    app = wx.GetApp() or wx.App(False)
    assert app is not None
    frame = wx.Frame(None)
    d = gui.ChoresDialog(frame, "Hero")
    try:
        assert d.who.GetCount() == len(tf.WHO) and d.who.GetSelection() == 0
        assert not d.who.IsThisEnabled()                        # aimed at other gangs' highlands
        d.fire.SetValue(True)                                   # (greyed while firing is unticked)
        d.turrets.items[:] = [67]
        d.aim.SetSelection(tf.AIMS.index("own"))
        d.sync_aim()
        assert d.who.IsThisEnabled()
        d.who.SetSelection(tf.WHO.index("friends"))
        got = d.fire_settings()
        assert got is not None and got["fire_spare_who"] == "friends"
    finally:
        d.Destroy()
        frame.Destroy()
