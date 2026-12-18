"""Small safeguards in the menu code: a menu that vanishes under the walking keys, a team invite
that is not the confirmation asked for, spoken messages without regex marks, a dialog that won't
close, a half-sent shard plan, an unsure sale said aloud, a shop that takes no order, and the
survey's unreadable files and repeated entries.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import atlas, paths, settings
from unclefarmer.engine import menus, survey, town
from unclefarmer.engine.botparts import base
from unclefarmer.engine.botparts.dialogs import DialogsMixin
from unclefarmer.engine import script as S
from conftest import as_bot, stand_in
from test_dialogs import DlgBot, entry, menu
from test_menu_index import PretendShop, ShopBot, reopening
from test_script import FakeBot
from test_survey import MenuBot, info, top
from test_town import DANI, MAGNUS, TownBot, menu as shop_menu, opt, shop_visits, shops

__all__ = ["shops"]      # its fixture: the potion sellers


@pytest.fixture(autouse=True)
def dialogs_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "LOGS", str(tmp_path))


# ================================================================ a menu that vanishes while walking to an entry
class Vanishing(DlgBot):
    """The menu is gone from the first walking key on (a window that closes, a server that takes it away)."""

    def __init__(self, top: dict[str, Any]) -> None:
        super().__init__(top=top)
        self.agent_version = 54               # no direct choice: the keys walk to the entry

    def key(self, k: str, ms: int = 60) -> None:
        self.keys.append(k)
        self.open, self.top = False, None


def test_a_menu_that_closes_while_the_cursor_goes_down_is_not_walked_on() -> None:
    b = Vanishing(menu(*[[entry("Entry %d" % n)] for n in range(1, 13)]))
    assert b.choose(r"^Entry 7$") is None
    assert b.keys == ["s"]                    # one press, then no more: they would walk the character
    assert any("couldn't move" in line for line in b.logs)


def test_a_menu_that_closes_while_the_cursor_goes_along_a_row_is_not_walked_on() -> None:
    b = Vanishing(menu([entry("Ali"), entry("Kick"), entry("Promote"), entry("Info")]))
    assert b.choose(r"^Info$") is None
    assert b.keys == ["d"]


# ================================================================ a team invite is not a confirmation
INVITE = 'Bob invites you to join the "Cats" team. Do you want to accept it?'


class Inviting(DlgBot):
    """An invitation over the menu the bot is working in; it can be answered with yes or no."""

    agent_version = 54

    def __init__(self) -> None:
        super().__init__(top=menu([{"flags": 0, "options": [INVITE]}], [entry("yes")], [entry("no")]))


def test_a_confirmation_is_not_answered_in_a_stranger_s_team_invite() -> None:
    b = Inviting()
    assert b.choose(base.CONFIRM) is None
    assert "enter" not in b.keys              # "yes" in the invite was not pressed
    assert b.closed == 1 and not b.open       # declined, as a popup is
    assert any("team invite" in line for line in b.logs)


def test_the_invite_is_still_accepted_by_the_accepting_call() -> None:
    from unclefarmer.engine import team
    b = Inviting()
    assert team.accept_invite(as_bot(b)) is True
    assert "enter" in b.keys


def test_a_menu_that_only_says_yes_is_still_confirmed() -> None:
    b = Inviting()
    b.top = menu([{"flags": 0, "options": ["Really delete it?"]}], [entry("yes")], [entry("no")])
    assert b.choose(base.CONFIRM) is not None


# ================================================================ no regex marks in what is said aloud
def test_a_pattern_is_read_as_its_words() -> None:
    assert menus.readable(town.item_pattern("Large Red Potion")) == "Large Red Potion"
    assert menus.readable(town.item_pattern("78 Memory Butterfly")) == "78 Memory Butterfly"
    assert menus.readable(r"Tulip\ City") == "Tulip City"
    assert menus.readable(r"^\s*yes\s*$") == "yes"
    assert menus.readable(r"\bsell\b") == "sell"
    assert menus.readable(base.CONFIRM).startswith("ok or yes or confirm")


def test_a_pattern_with_no_word_in_it_is_said_as_it_is() -> None:
    assert menus.readable(r"^\s*$") == r"^\s*$"
    assert menus.readable("") == ""


def test_the_missing_entry_is_said_without_backslashes() -> None:
    b = Vanishing(menu([entry("Large Blue Potion")]))
    b.agent_version = 54
    assert b.choose(town.item_pattern("Large Red Potion")) is None
    said = [line for line in b.logs if "no entry like" in line]
    assert said == ['the menu has no entry like "Large Red Potion"']


def test_a_script_choose_that_fails_says_the_words_not_the_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    bot = FakeBot()
    monkeypatch.setattr(bot, "choose", stand_in(bot.choose, lambda pattern: None))
    with pytest.raises(base.Stopped) as caught:
        S.Runner(as_bot(bot), "choose Tulip City").run()
    assert str(caught.value) == 'no menu entry like "Tulip City"'


# ================================================================ closing the dialogs says when it didn't
class Closing(DlgBot):
    close_dialogs = DialogsMixin.close_dialogs  # pyright: ignore[reportAssignmentType]  (the real one answers a bool)

    def __init__(self, stubborn: bool, presses: int = 1) -> None:
        super().__init__(top=menu([entry("Respawn")]))
        self.stubborn, self.needs = stubborn, presses

    def key(self, k: str, ms: int = 60) -> None:
        self.keys.append(k)
        if not self.stubborn and self.keys.count("esc") >= self.needs:
            self.open, self.top = False, None


def test_close_dialogs_says_it_closed() -> None:
    b = Closing(stubborn=False, presses=2)
    assert b.close_dialogs() is True
    assert b.keys == ["esc", "esc"]


def test_close_dialogs_says_it_did_not_when_a_window_stays() -> None:
    b = Closing(stubborn=True)
    assert b.close_dialogs() is False
    assert b.keys == ["esc"] * 6
    assert any("stayed open" in line for line in b.logs)


def test_a_window_that_closes_on_the_last_press_counts_as_closed() -> None:
    b = Closing(stubborn=False, presses=6)
    assert b.close_dialogs() is True


# ================================================================ a shard plan the agent half sent
class HalfSent(PretendShop):
    """The agent's packets of a plan go out one by one, and the connection fails after the first."""

    def send(self, line: str) -> str:
        reply = super().send(line)
        return "error: java.io.IOException: broken pipe" if line.startswith("sharddirectall ") else reply


def test_a_plan_that_failed_after_its_first_sale_is_not_sold_again_from_the_start(
        monkeypatch: pytest.MonkeyPatch) -> None:
    game = HalfSent("market", {"Level 1 Turquoise Shard": 50, "Level 1 Sapphire Shard": 40}, version=56)
    game.direct_takes = 1
    reopening(game, monkeypatch)
    b = ShopBot(game)
    town.sell_shards(as_bot(b), ["Level 1 Turquoise Shard", "Level 1 Sapphire Shard"],
                     at_most={"level 1 turquoise shard": 30, "level 1 sapphire shard": 25})
    assert game.trades == [("sell", "Level 1 Turquoise Shard", 30), ("sell", "Level 1 Sapphire Shard", 25)]
    assert game.bag["Level 1 Turquoise Shard"] == 20     # the keep rule held: sold once, not twice


def test_a_plan_the_agent_refused_before_sending_is_sold_one_by_one_without_waiting_for_the_bag(
        monkeypatch: pytest.MonkeyPatch) -> None:
    game = PretendShop("market", {"Level 1 Turquoise Shard": 30}, version=56)
    reopening(game, monkeypatch)
    b = ShopBot(game)
    real = game.send
    game.send = lambda line: "refused: no Shard Broker is selected" if line.startswith("sharddirectall") else real(line)  # type: ignore[method-assign]
    before = b.clock.now
    town.sell_shards(as_bot(b), ["Level 1 Turquoise Shard"])
    assert game.trades == [("sell", "Level 1 Turquoise Shard", 30)]
    assert b.clock.now - before < town_settle() + 5


def town_settle() -> float:
    from unclefarmer.engine import transactions
    return transactions.SETTLE_SECONDS


@pytest.mark.parametrize(("answer", "outcome"), [
    ("sent all 2", "sent"),
    ("refused: no menu is open", "not sent"),
    ("error: the game's connection wasn't found", "not sent"),
    ("unknown command: sharddirectall", "not sent"),
    ("error: java.io.IOException", "unsure"),
    ("", "unsure"),
])
def test_what_the_agent_says_of_a_plan_is_sorted_by_how_far_it_may_have_gone(answer: str, outcome: str) -> None:
    class Link:
        def send(self, line: str) -> str:
            return answer
    b = ShopBot(PretendShop("market", {}, version=56))
    b.a = Link()                                      # type: ignore[assignment]
    assert menus.shard_sell_direct_all(as_bot(b), [(20665, 5), (20405, 5)]) == outcome


# ================================================================ a sale that is not confirmed says what isn't tried
def test_an_unsure_sale_in_steps_says_the_rest_is_left_for_the_bag_check() -> None:
    game = PretendShop("market", {"Level 1 Turquoise Shard": 5000}, version=56)
    game.shardsell_reply = "refused: the Shard Market did not finish the sale"
    b = ShopBot(game)
    sold = town.shard_trade(as_bot(b), "Level 1 Turquoise Shard", "sell", 5000)
    assert sold == 2000
    assert any("wasn't confirmed" in line and "3000" in line for line in b.spoken)


def test_a_sale_that_fits_one_step_says_nothing_extra() -> None:
    game = PretendShop("market", {"Level 1 Turquoise Shard": 30}, version=56)
    game.shardsell_reply = "refused: the Shard Market did not finish the sale"
    b = ShopBot(game)
    town.shard_trade(as_bot(b), "Level 1 Turquoise Shard", "sell", 30)
    assert not any("wasn't confirmed" in line for line in b.spoken)


# ================================================================ a shop that takes no order
def test_a_shop_that_took_no_order_is_followed_by_the_next_nearest(monkeypatch: pytest.MonkeyPatch,
                                                                    shops: dict[Any, float]) -> None:
    went = shop_visits(monkeypatch)
    tb = TownBot()
    tb.dialog = lambda: {"open": 1, "top": shop_menu(opt("Large Red Potion"))}

    def pick(b: Any, pattern: str, quantity: int | None = None) -> bool:
        if went[-1] != DANI:
            return False                              # Magnus's "how many" box never took the number
        tb.add("Large Red Potion", quantity or 0)
        return True
    monkeypatch.setattr(town, "pick", stand_in(town.pick, pick))
    assert town.buy(as_bot(tb), "Large Red Potion", 2) == 2
    assert went == [MAGNUS, DANI]
    assert any("Potion Merchant Magnus took no order" in line for line in tb.lines)


def test_a_number_the_game_did_not_confirm_but_took_is_counted_not_bought_twice(
        monkeypatch: pytest.MonkeyPatch, shops: dict[Any, float]) -> None:
    went = shop_visits(monkeypatch)
    tb = TownBot()
    tb.dialog = lambda: {"open": 1, "top": shop_menu(opt("Large Red Potion"))}

    def pick(b: Any, pattern: str, quantity: int | None = None) -> bool:
        tb.add("Large Red Potion", quantity or 0)    # the order went through, the box was slow to close
        return False
    monkeypatch.setattr(town, "pick", stand_in(town.pick, pick))
    assert town.buy(as_bot(tb), "Large Red Potion", 2) == 2
    assert went == [MAGNUS]


def test_every_shop_taking_no_order_ends_in_the_none_answered_stop(monkeypatch: pytest.MonkeyPatch,
                                                                    shops: dict[Any, float]) -> None:
    shop_visits(monkeypatch)
    tb = TownBot()
    tb.dialog = lambda: {"open": 1, "top": shop_menu(opt("Large Red Potion"))}
    monkeypatch.setattr(town, "pick", stand_in(town.pick, lambda b, pattern, quantity=None: False))
    with pytest.raises(base.Stopped):
        town.buy(as_bot(tb), "Large Red Potion", 2)


# ================================================================ the survey's own files
@pytest.fixture
def survey_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(survey, "OUT", str(tmp_path / "survey"))
    monkeypatch.setattr(survey, "_TEXTS", survey.TextCache())
    monkeypatch.setattr(settings, "load_app", stand_in(settings.load_app, lambda: {"game_folder": ""}))
    monkeypatch.setattr(atlas, "name", stand_in(atlas.name, lambda mid: "Map %s" % mid))
    return tmp_path / "survey"


def put(folder: Path, mid: int, raw: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("%d.json" % mid)
    path.write_bytes(raw)
    return path


def test_a_record_that_is_not_json_is_kept_aside_and_begun_again(survey_dir: Path) -> None:
    path = put(survey_dir, 7, b'{"npcs": {"A@1,1": ')
    rec = survey.Record(7)
    assert rec.data["npcs"] == {} and rec.data["map"] == 7
    assert os.path.exists(str(path) + ".corrupt")
    assert survey.done(7) is False                        # no trace for the other maps of a survey


def test_a_record_without_npcs_is_kept_aside_too(survey_dir: Path) -> None:
    path = put(survey_dir, 8, b'{"map": 8}')
    assert survey.Record(8).data["npcs"] == {}
    assert os.path.exists(str(path) + ".corrupt")
    put(survey_dir, 9, b'[1, 2]')
    assert survey.Record(9).data["npcs"] == {}


def test_a_record_saved_by_notepad_with_a_byte_order_mark_is_read(survey_dir: Path) -> None:
    path = put(survey_dir, 10, b'\xef\xbb\xbf{"map": 10, "npcs": {"Bob@1,1": {"name": "Bob", "x": 1, "y": 1, "id": -4}}}')
    rec = survey.Record(10)
    assert list(rec.data["npcs"]) == ["Bob@1,1"]
    assert not os.path.exists(str(path) + ".corrupt")


def test_a_good_record_is_read_as_before(survey_dir: Path) -> None:
    put(survey_dir, 11, b'{"map": 11, "npcs": {}, "swept": true}')
    rec = survey.Record(11)
    assert rec.data["swept"] is True
    assert not os.path.exists(str(survey_dir / "11.json.corrupt"))


def test_the_game_s_texts_are_read_again_once_the_game_folder_is_known(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, survey_dir: Path) -> None:
    folder: dict[str, Any] = {"game_folder": ""}
    monkeypatch.setattr(settings, "load_app", stand_in(settings.load_app, lambda: dict(folder)))
    assert survey.item_names() == set() and survey.described() == {}
    more = tmp_path / "game" / "language" / "english" / "more"
    more.mkdir(parents=True)
    (more / "item.txt").write_text("Level $1 Opal Shard\nLevel $1 Opal Shard\n\n", encoding="utf-8")
    (more / "role_description_npc.txt").write_text("x\nShard Broker;npc;sells shards\n\n", encoding="utf-8")
    folder["game_folder"] = str(tmp_path / "game")
    assert survey.item_names() == {"level opal shard"}
    assert "shard broker" in survey.described()


def test_an_unknown_game_folder_does_not_read_from_the_working_folder(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, survey_dir: Path) -> None:
    monkeypatch.chdir(tmp_path)
    more = tmp_path / "language" / "english" / "more"
    more.mkdir(parents=True)
    (more / "item.txt").write_text("Level $1 Opal Shard\nLevel $1 Opal Shard\n\n", encoding="utf-8")
    assert survey.item_names() == set()


def test_two_entries_of_the_same_text_are_followed_once() -> None:
    class Counting(MenuBot):
        talks = 0

        def talk(self, name: str, at: tuple[float, float] | None = None, stand: tuple[float, float] | None = None) -> bool:
            self.talks += 1
            return super().talk(name, at, stand)

    b = Counting({(): top([[info("About")], [info("About")]]), ("About",): top([[info("History")]]),
                  ("About", "History"): top([[info("Done")]])})
    pages = survey.explore(as_bot(b), survey.Record(5), {"name": "Guard", "x": 1, "y": 1})
    assert [tuple(p["path"]) for p in pages] == [(), ("About",), ("About", "History"), ("About", "History", "Done")]
    assert b.talks == 4                                    # each page once, the repeated entry not again


# ================================================================ complements
def test_words_are_joined_with_or_only_where_the_pattern_says_so() -> None:
    assert menus.readable(r"^\s*(yes|no)\s*$") == "yes or no"
    assert menus.readable(r"Buy\ (goods|wares)") == "Buy goods or wares"
    assert menus.readable(r"Level\s+3\s+Ruby\ Shard\s+secret room\s+4(?!\d)") == "Level 3 Ruby Shard secret room 4"
    assert menus.readable(r"go(\s*\((a|b)\))?now") == "go now"       # the optional group's "|" says nothing of "now"
    assert menus.readable(r"(^|[;|]\s*)Tulip\ City") == "Tulip City"


def test_a_broken_record_is_kept_aside_once_however_often_its_map_is_asked_for(survey_dir: Path) -> None:
    path = put(survey_dir, 12, b'{"npcs": ')
    for _round in range(3):
        assert survey.Record(12).data["npcs"] == {}
        assert survey.done(12) is False
    assert os.path.exists(str(path) + ".corrupt")
    assert not os.path.exists(str(path) + ".corrupt.2")
    assert not os.path.exists(path)                 # moved: the next record of the map starts clean


def test_a_record_saved_after_a_broken_one_is_read_back(survey_dir: Path) -> None:
    put(survey_dir, 13, b"not json")
    rec = survey.Record(13)
    rec.data["swept"] = True
    rec.save()
    assert survey.Record(13).data["swept"] is True
    assert not os.path.exists(str(survey_dir / "13.json.corrupt.2"))
