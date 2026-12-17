# pyright: reportPrivateUsage=false
"""Text typed by a player or sent by the game is read as a number only when it is made of the digits
0-9: str.isdigit() is also true for "²" or "①", which int() cannot read, so each reader refuses them."""
from __future__ import annotations

from pathlib import Path

import pytest

from unclefarmer import chat, gamekeys, phrases, report
from unclefarmer.engine import logout, menus
from unclefarmer.gui import plan, teamtab

ODD = ["²", "①", "²³"]


@pytest.mark.parametrize("odd", ODD)
def test_a_wait_with_a_superscript_digit_is_not_a_number(odd: str) -> None:
    assert logout.minutes_in(odd, 30) is None


def test_a_wait_in_arabic_digits_is_still_not_read() -> None:
    assert logout.minutes_in("٣٤", 30) is None
    assert logout.minutes_in("45", 30) == 45



@pytest.mark.parametrize("odd", ODD)
def test_a_room_key_with_such_a_digit_has_no_room(odd: str) -> None:
    assert chat.room_of("5@" + odd) == ("5", 0)
    assert chat.room_of("5@10") == ("5", 10)


def feed_asking(reply: str) -> chat.Feed:
    feed = chat.Feed.__new__(chat.Feed)
    feed.known, feed.ids, feed.sender = {}, {}, None
    asked: list[str] = []
    feed.asked = asked          # type: ignore[attr-defined]

    def ask(line: str) -> str:
        asked.append(line)
        return reply
    feed._ask = ask             # type: ignore[method-assign]
    return feed


@pytest.mark.parametrize("odd", ODD)
def test_a_player_typed_as_such_a_digit_is_looked_up_by_name(odd: str) -> None:
    feed = feed_asking("0")
    assert feed.id_of(odd) is None
    assert feed.asked == ["idof " + odd]       # type: ignore[attr-defined]
    assert feed_asking("0").id_of("123") == 123


def test_the_parts_count_of_a_sent_voice_is_read_only_from_plain_digits() -> None:
    feed = chat.Feed.__new__(chat.Feed)
    feed.voice_parts, feed.sender = 0, None
    feed.version, feed.unsupported = 99, False
    feed._ask = lambda line: "sent ²"       # type: ignore[method-assign]
    feed.send_voice("4")
    assert feed.voice_parts == 1


@pytest.mark.parametrize("odd", ODD)
def test_a_phrase_line_with_such_a_slot_is_ignored(tmp_path: Path, odd: str) -> None:
    folder = tmp_path / "users" / "7"
    folder.mkdir(parents=True)
    (folder / "phrase").write_text("%s,lost\n3,kept\n" % odd, encoding="utf-8")
    assert phrases.read(str(tmp_path), 7) == {3: "kept"}


@pytest.mark.parametrize("odd", ODD)
def test_a_cell_with_such_a_digit_is_refused_not_raised(odd: str) -> None:
    assert plan.parse_cells("12,%s" % odd, 2) is None
    assert plan.parse_cells("12,34; 5,6", 2) == [[12, 34], [5, 6]]


@pytest.mark.parametrize("odd", ODD)
def test_a_team_id_with_such_a_digit_stays_a_name(odd: str) -> None:
    assert teamtab.names_list("%s, 12" % odd) == [odd, 12]


@pytest.mark.parametrize("odd", ODD)
def test_a_picked_answer_with_such_a_digit_has_no_place(odd: str) -> None:
    got = menus._picked("picked bag %s 3 55" % odd, 55, "Opal", None)
    assert (got["row"], got["col"]) == (-1, -1)
    got = menus._picked("picked bag 2 3 55", 55, "Opal", None)
    assert (got["row"], got["col"]) == (2, 3)


@pytest.mark.parametrize("odd", ODD)
def test_a_rolled_log_part_with_such_a_number_is_not_a_part(tmp_path: Path, odd: str) -> None:
    log = tmp_path / "a.log"
    log.write_text("x", encoding="utf-8")
    (tmp_path / ("a.log." + odd)).write_text("x", encoding="utf-8")
    (tmp_path / "a.log.2").write_text("x", encoding="utf-8")
    assert report._with_parts(str(log)) == [str(log), str(tmp_path / "a.log.2")]


@pytest.mark.parametrize("odd", ODD)
def test_a_key_name_with_such_a_digit_is_no_key(odd: str) -> None:
    for name in ("NUM", "NUMPAD", "F"):
        assert gamekeys._key(name + odd) is None
    assert gamekeys._key("F5") == "f5"


