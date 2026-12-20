# pyright: reportPrivateUsage=false
"""What the script check refuses before anything runs: values that can't be right (a negative wait, a
key the game has no name for, a name nothing gives a value), lines that would be accepted and then
do nothing (a login inside a block), and the words that need no quoting (an apostrophe in a name)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import as_bot
from test_script import FakeBot
from unclefarmer import keynames
from unclefarmer.engine import script as S
from unclefarmer.engine.bot import Stopped


def refused(text: str) -> str:
    """The message the check gives for a script it refuses (the test fails when it accepts it)."""
    message = S.check(text)
    assert message is not None, "accepted: %r" % text
    return message


# ---------------------------------------------------------------- apostrophes and comments
def test_an_apostrophe_in_a_name_needs_no_quotes() -> None:
    main, _subs, _stop = S.parse("talk Mary's Shop\nuse Dragon's Blood\nuse 'Dragon Blood'\nkey '")
    assert main[0].opts["npc"] == "Mary's Shop"
    assert main[1].opts["item"] == "Dragon's Blood"
    assert main[2].opts["item"] == "Dragon Blood"          # single quotes still keep a name together
    assert main[3].opts["key"] == "'"


def test_several_apostrophes_in_one_line_are_all_kept() -> None:
    main, _subs, _stop = S.parse("talk Mary's Shop's\nuse Dragon's Blood and Phoenix's Feather\n"
                                 "use \"Dragon's Blood\"\nuse 'Dragon Blood'")
    assert main[0].opts["npc"] == "Mary's Shop's"
    assert main[1].opts["item"] == "Dragon's Blood and Phoenix's Feather"     # not "Dragons Blood and Phoenixs Feather"
    assert main[2].opts["item"] == "Dragon's Blood"
    assert main[3].opts["item"] == "Dragon Blood"


def test_a_line_with_a_lone_quote_is_still_refused() -> None:
    assert "unbalanced quotes" in refused('talk "Mary')


def test_a_comment_after_an_apostrophe_is_cut_off() -> None:
    main, _subs, _stop = S.parse("say it's fine # a comment\nsay 'a # b' # c")
    spoken = ["".join(p for p in node.opts["parts"]) for node in main]
    assert spoken == ["it's fine", "'a # b'"]               # a # inside a quoted text stays


# ---------------------------------------------------------------- subs, login, recursion
def test_two_subs_of_one_name_are_refused() -> None:
    assert "already a sub named a" in refused("sub a\nsay one\nend\nsub a\nsay two\nend")


def test_a_login_inside_a_block_is_refused_as_anywhere_but_the_first_line() -> None:
    assert "login must be the first command" in refused("if 1 == 1\nlogin Bob\nsay hi\nend")
    assert "login must be the first command" in refused("repeat 2\nwhile 1\nlogin Bob\nend\nend")
    assert "login must be the first command" in refused("sub a\nif 1\nlogin Bob\nend\nend")
    assert S.check("login Bob\nsay hi") is None
    assert S.login_target("login Bob\nsay hi") == "Bob"


def test_the_recursion_message_names_the_sub_that_calls_itself() -> None:
    text = "sub a\ncall b\nend\nsub b\ncall c\nend\nsub c\ncall b\nend\ncall a"
    assert "b ends up calling itself" in refused(text)
    assert "a ends up calling itself" in refused("sub a\ncall a\nend\ncall a")


# ---------------------------------------------------------------- numbers
@pytest.mark.parametrize("line", ["repeat -2\nend", "repeat 2.5\nend", "farm kills=0.5", "farm kills=2.9", "farm kills=-3",
                                  "farm minutes=-10", "wait -5", "hold up -5", "key a -4", "walk 5 -3", "walk -1 4",
                                  "farm area=-1,0,5,5"])
def test_a_negative_or_fractional_limit_is_refused(line: str) -> None:
    assert refused(line)


@pytest.mark.parametrize("line", ["repeat\nend", "repeat 0\nend", "repeat 3\nend", "farm kills=0", "farm kills=200",
                                  "farm minutes=0.5", "farm minutes=0", "wait 0", "wait 2.5", "hold up 1.5",
                                  "key a 120", "walk 5 3", "walk 5.5 3", "farm area=1,1,9,9"])
def test_the_usual_limits_stay_accepted(line: str) -> None:
    assert S.check(line) is None


def test_a_hold_has_a_longest_time() -> None:
    assert "hold: seconds is from 0 to 86400" in refused("hold up 99999999")
    assert S.check("hold up 86400") is None and "from 0 to 86400" in refused("hold up 86401")


def test_exponent_digits_are_a_script_error_not_a_crash() -> None:
    for text in ("keep_drop ²", "keep_level ²", "market search max=²", "market buy item=\"A\" count=² max=1"):
        assert S.check(text) is not None                   # a message, not a ValueError


def test_the_words_of_survey_and_farm_options_take_any_case() -> None:
    main, _subs, _stop = S.parse("survey Cities\nsurvey HERE brief\nfarm patrol=Random elites=AVOID")
    assert main[0].opts["scope"] == "cities" and main[1].opts["scope"] == "here" and main[1].opts["brief"]
    assert main[2].opts["patrol"] == "random" and main[2].opts["elites"] == "avoid"


def test_an_unknown_farm_map_is_named_not_the_rest_of_the_line() -> None:
    message = refused("farm map=Nowhere minutes=5 patrol=random")
    assert message.endswith("unknown map: Nowhere")


def test_a_count_of_zero_moves_nothing_and_goes_nowhere(monkeypatch: pytest.MonkeyPatch) -> None:
    went: list[tuple[Any, ...]] = []
    def no_restart(b: object, job: str) -> None:
        return None
    monkeypatch.setattr(S.restarts, "hold", no_restart)               # (no server restart to wait for)

    def mover(name: str) -> Callable[[object, str, int | None], None]:
        def move(b: object, item: str, n: int | None) -> None:
            went.append((name, item, n))
        return move
    for name in ("buy", "withdraw", "sell", "deposit"):
        monkeypatch.setattr(S.town, name, mover(name))
    bot = FakeBot()
    S.Runner(as_bot(bot), "buy 0 Red Potion\nsell Milkfish 0\nwithdraw 0 Ore\ndeposit Ore 0").run()
    assert went == []
    assert sum("the count is 0" in line for line, _speak in bot.logs) == 4
    S.Runner(as_bot(bot), "buy 3 Red Potion\nsell Milkfish\ndeposit Ore 2").run()
    assert went == [("buy", "Red Potion", 3), ("sell", "Milkfish", None), ("deposit", "Ore", 2)]


# ---------------------------------------------------------------- keys
def test_a_key_the_game_has_no_name_for_is_refused_before_the_run() -> None:
    assert "banana isn't a key" in refused("key banana")
    assert "zzz isn't a single key" in refused("hold zzz 5")
    assert "isn't a single key" in refused("hold lctrl+a 5")          # the agent holds one key at a time
    assert refused("key f13")


@pytest.mark.parametrize("line", ["key a", "key Space 100", "key lctrl+alt+down", "key f12", "key .", "key num5",
                                  "hold up 2", "hold Shift 1", "hold ' 1"])
def test_the_keys_of_the_script_help_are_accepted(line: str) -> None:
    assert S.check(line) is None


def test_the_key_names_are_the_ones_the_agent_has() -> None:
    """keynames.KNOWN_KEYS is the agent's own KEYS table (agent/.../Keys.java), name for name."""
    java = (Path(__file__).resolve().parent.parent / "agent/src/unclefarmer/agent/Keys.java").read_text(encoding="utf-8")
    names = set(re.findall(r'KEYS\.put\("((?:\\\\|[^"\\])+)"', java))
    names = {n.replace("\\\\", "\\") for n in names} - {"f", "num"}       # ("f" + n and "num" + n are built by loops)
    names |= {chr(c) for c in range(ord("a"), ord("z") + 1)} | set("0123456789")      # filled by loops in the agent
    names |= {"f%d" % i for i in range(1, 13)} | {"num%d" % i for i in range(10)}
    assert keynames.KNOWN_KEYS == names


# ---------------------------------------------------------------- names
def test_a_name_nothing_gives_a_value_is_refused_where_it_is_written() -> None:
    assert "HP_PCT isn't a value" in refused("if HP_PCT < 30\nsay low\nend")
    assert "hpp isn't a value" in refused("stop_when hpp < 3")
    assert "foo isn't a value" in refused("say HP {foo}")
    assert "x2 isn't a value" in refused("farm map=5361 until=x2 > 3")
    assert "late isn't a value" in refused("on_stop\nsay {late}\nend")
    assert refused("repeat\nwhile hp_pct < 50 or lvl > 3\nbreak\nend\nend")


def test_a_name_given_by_a_set_anywhere_in_the_script_is_known() -> None:
    assert S.check("set rounds = 0\nrepeat 2\nset rounds = rounds + 1\nsay {rounds} {bag(\"Milkfish\")}\nend") is None
    assert S.check("sub a\nset made = 1\nend\nif made == 1\nsay {made} {near(\"Bob\")} {kills} {used}\nend") is None
    assert S.check("stop_when hp_pct < 30 and not in_dungeon : low\nif boss != \"\" and boss_dist < 20\nsay a\nend") is None


def test_a_value_read_before_its_set_still_says_so_at_run_time() -> None:
    with pytest.raises(Stopped, match="later has no value yet"):
        S.Runner(as_bot(FakeBot()), "say {later}\nset later = 1").run()


def test_a_word_of_the_language_can_not_be_set() -> None:
    for name in ("true", "False"):
        assert "can't be set" in refused("set %s = 5" % name)
    assert S.check("set bags = 5") is None


def test_a_function_s_name_still_holds_a_value_as_it_always_did() -> None:
    """`set round = 1` was read back as 1 before the check existed, and the function still works."""
    assert S.check("set round = 1\nset round = round + 1\nsay {round} {round(2.4)}") is None
    runner = S.Runner(as_bot(FakeBot()), "set max = 100\nset min = max - 1\nsay {min} {max(1, 2)}")
    runner.run()
    assert runner.vars["max"] == 100 and runner.vars["min"] == 99
    assert "isn't a value" in refused("say {round}")                   # read with no set anywhere: still a typo


def test_an_error_inside_a_function_is_not_taken_for_a_missing_value() -> None:
    bot = FakeBot(bag=[{"name": "Milkfish"}])                          # an answer with no count
    with pytest.raises(Stopped) as raised:
        S.Runner(as_bot(bot), 'say {bag("Milkfish")}').run()
    assert "set it first" not in str(raised.value) and "no count" in str(raised.value)


# ---------------------------------------------------------------- expressions
def test_formatting_a_text_with_percent_is_refused_before_it_allocates() -> None:
    with pytest.raises(ValueError, match="can't be formatted"):
        S.evaluate(S.compile_expr('"%300000000d" % 1', 1), {}, {})
    assert S.evaluate(S.compile_expr("7 % 4", 1), {}, {}) == 3


def test_monsters_in_one_condition_is_one_reading() -> None:
    reads: list[int] = []
    bot = FakeBot()

    def targets(snap: dict[str, Any]) -> list[Any]:
        reads.append(1)
        return [object()] * (2 if len(reads) == 1 else 9)         # the game changes between two readings
    bot.targets = targets                                          # type: ignore[method-assign]
    run = S.Runner(as_bot(bot), "say x")
    assert run.value(S.compile_expr("monsters > 0 and monsters < 5", 1), 1) is True
    assert len(reads) == 1
    run.value(S.compile_expr("monsters", 1), 1)
    assert len(reads) == 2                                         # the next evaluation reads again


# ---------------------------------------------------------------- the help
def test_the_script_help_lists_every_command_variable_and_function() -> None:
    doc = S.__doc__ or ""
    for word in S.COMMANDS:
        if word not in S.BLOCKS and word not in ("else", "elif", "end"):
            assert re.search(r"^\s*%s\b" % re.escape(word), doc, re.M), word
    for name in S.VARIABLES:
        assert re.search(r"\b%s\b" % name, doc), name
    for name in S.FUNCTIONS:
        assert re.search(r"\b%s\b" % name, doc), name
