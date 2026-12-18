"""A command that takes nothing refuses a word after it: `clean_bag check` used to be accepted by the
script check and then threw things away for real (the word was ignored, there is no Check only)."""

from __future__ import annotations

import pytest

from unclefarmer.engine import script as S

NOTHING = ("restock", "sell_shards", "clean_bag", "update_shard_prices", "store_items", "heal", "hearthstone",
           "manage_team")


@pytest.mark.parametrize("cmd", NOTHING)
@pytest.mark.parametrize("extra", ("check", "now", "5"))
def test_a_word_after_a_command_that_takes_nothing_is_refused(cmd: str, extra: str) -> None:
    with pytest.raises(S.ScriptError) as error:
        S.parse(f"{cmd} {extra}")
    assert cmd in str(error.value)
    assert "line 1" in str(error.value)


@pytest.mark.parametrize("cmd", NOTHING)
def test_the_bare_command_is_still_accepted(cmd: str) -> None:
    main, _subs, _stop = S.parse(cmd)
    assert [node.kind for node in main] == [cmd]


@pytest.mark.parametrize("text", (
    "if 1\nsay a\nend extra words",
    "if 1\nsay a\nelse if 2\nsay b\nend",
    "repeat 2\nbreak now\nend",
    "on_stop later\nsay a\nend",
))
def test_extra_words_after_the_block_words_are_refused(text: str) -> None:
    with pytest.raises(S.ScriptError):
        S.parse(text)


def test_comments_and_blank_space_after_a_bare_command_are_not_extra_words() -> None:
    main, _subs, _stop = S.parse("clean_bag   # throw the list away\nheal\t\nif 1\nsay a\nelse # nothing\nsay b\nend # done")
    assert [node.kind for node in main] == ["clean_bag", "heal", "if"]


def test_commands_that_take_a_word_still_do() -> None:
    main, _subs, _stop = S.parse("stop done for today\nsub a\nsay x\nend\ncall a")
    assert [node.kind for node in main] == ["stop", "call"]
