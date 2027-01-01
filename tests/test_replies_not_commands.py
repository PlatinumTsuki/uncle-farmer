# pyright: reportPrivateUsage=false
# White-box test: it names the functions whose strings are sent back to the player who asked.
"""No line the bot writes by itself may be read as a command by another of the player's characters that
trusts this one, in any language of lang/. "Home." answered to `home` sent that character home too, and
two characters went on answering "Send buff, or buff off." to each other."""

from __future__ import annotations

import ast
import collections
import glob
import os
import re
from collections.abc import Iterator

import pytest

from conftest import HostStub
from unclefarmer import chat, i18n, messages, paths

# where the lines of an answer are written: every string of messages.py, and of these functions
ANSWERS: dict[str, tuple[str, ...]] = {
    "messages.py": (),
    "nearby.py": ("players_text", "pet_text"),
    "stats.py": ("short", "_zone_words", "spoken_time", "tool_name"),
    "engine/follow.py": ("come_to", "_come_to", "_come_to_them", "_come_poisoned", "_wait_by_zone", "_come_up",
                         "_come_where_known", "_look_for", "_come_stuck"),
    "engine/botparts/travel.py": ("short_walk_line",),     # (a message's `home`: "Stopped: ..." with it)
    "engine/poisonmap.py": ("come_answer", "pm_note", "home_at_the_door", "_unread_line"),
    "engine/hazards.py": ("pm_note", "_on_the_way"),
    "engine/team.py": ("accept_application", "make_leader", "leave"),
    "engine/logout.py": ("wait_out",),
    "engine/runner.py": ("_wrap_up",),
    "engine/botparts/health.py": ("_ask_respawn",),
    "gui/mainparts/runs.py": ("follow_for", "_start_follow", "unfollow", "errand_for", "start", "owner_note",
                              "game_busy"),
    "gui/mainparts/talk.py": ("start_bot",),
    "gui/mainparts/chain.py": ("chain_next",),
}
WORDS = [*messages.COMMANDS, *messages.ALIASES]
# what a name, a plan or a word typed by someone could be, when an answer quotes it
QUOTED = [*WORDS, "wait 45", "come here", "Home.", "quit game"]
LANGUAGES = ["en", *sorted(os.path.basename(os.path.dirname(os.path.dirname(mo)))
                           for mo in glob.glob(os.path.join(paths.LANG, "*", "LC_MESSAGES", "unclefarmer.mo")))]


def _strings_of(where: str, functions: tuple[str, ...]) -> Iterator[str]:
    with open(os.path.join(paths.APP, "unclefarmer", *where.split("/")), encoding="utf-8") as f:
        tree = ast.parse(f.read())
    scopes: list[ast.AST] = [tree]
    if functions:
        found = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in functions]
        assert {n.name for n in found} == set(functions), "%s: a function that answers was renamed" % where
        scopes = list(found)
    for scope in scopes:
        for node in ast.walk(scope):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("_", "N_")
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                yield node.args[0].value


SENTENCES = sorted({text for where, functions in ANSWERS.items() for text in _strings_of(where, functions)})


@pytest.fixture(params=LANGUAGES)
def language(request: pytest.FixtureRequest) -> Iterator[str]:
    code: str = request.param
    i18n.load(code)
    yield code
    i18n.load("en")


def filled(sentence: str, value: str) -> str:
    """The sentence in the language loaded, every {placeholder} holding value."""
    return re.sub(r"\{\w+[^{}]*\}", lambda _hole: value, i18n._(sentence))


def obeyed(lines: list[str]) -> list[str]:
    """Those of the lines, each cut as it is sent, that a trusting character would take for a command."""
    return [part for line in lines for part in chat.parts(line) if messages.parse_command(part)]


class Recorder(messages.Messenger):
    """A messenger that only queues."""

    def __init__(self) -> None:
        super().__init__(1, HostStub())

    def queued_texts(self) -> list[str]:
        return [text for _to, _name, text, _when in self.queued()]


def test_every_language_is_read() -> None:
    assert {"en", "es", "fr", "pt_BR", "tr", "ur"} <= set(LANGUAGES)
    assert len(SENTENCES) > 150 and "Send buff, or buff off." in SENTENCES and "I'm home." in SENTENCES


def test_the_catalog_loaded_is_the_one_asked_for(language: str) -> None:
    assert (i18n._("Send buff, or buff off.") == "Send buff, or buff off.") == (language == "en")


def test_no_sentence_of_an_answer_is_worded_like_a_command(language: str) -> None:
    # (a sentence that opens with what it quotes is judged with that value, below)
    worded = [s for s in SENTENCES if not i18n._(s).startswith("{") and obeyed([filled(s, "1")])]
    assert not worded, {s: i18n._(s) for s in worded}


def test_help_for_every_command_is_answered_as_worded(language: str) -> None:
    m = Recorder()
    for word in [*messages.COMMANDS, *messages.ALIASES, "quit game"]:
        answer = m.cmd_help(5, "Friend", word)
        assert answer is not None
        m.send(5, "Friend", answer, first=True)
    assert m.cmd_help(5, "Friend", "") is None
    lines = m.queued_texts()
    assert lines and not obeyed(lines)
    assert not [line for line in lines if line.startswith(messages.NOT_A_COMMAND)]


def test_no_answer_is_obeyed_whatever_it_quotes(language: str) -> None:
    m = Recorder()
    for sentence in SENTENCES:
        for value in QUOTED:
            m.send(5, "Friend", filled(sentence, value))
    assert not obeyed(m.queued_texts())


def test_the_reply_to_a_stranger_is_never_obeyed() -> None:
    cfg = dict(messages.DEFAULTS)
    lines = [messages.address(line, name, cfg)
             for line in [*messages.DEFAULT_REPLIES.splitlines(), *messages.DEFAULT_GOODBYES.splitlines(),
                          "help", "Stop", "wait 45", "come to the gate later"]
             for name in ("Hero", "Wait", "Come", "Stop")]
    m = Recorder()
    for line in lines:
        m.send(5, "Hero", line)
    assert not obeyed(m.queued_texts())


@pytest.mark.parametrize("line", ["home", "Home.", "help follow", "wait 45", "come Wolf Prairie", "buff off",
                                  "respawn map", "quit game", "start wolves", "stop!"])
def test_what_the_player_types_goes_as_written(line: str) -> None:
    m = Recorder()
    m.send(5, "Bob", line, typed=True)
    assert m.queued_texts() == [line]
    assert messages.parse_command(line)                      # still a command where it arrives


def test_a_line_that_would_be_obeyed_goes_behind_a_dash() -> None:
    assert messages.not_orders("Home.") == ["- Home."]
    assert messages.not_orders("I'm home.") == ["I'm home."]
    assert messages.not_orders("") == [""]


def test_a_later_part_of_a_long_line_is_not_obeyed_either() -> None:
    text = "x" * 199 + " stop"
    assert obeyed([text]) == ["stop"]
    assert messages.not_orders(text) == ["x" * 199, "- stop"]


def test_a_dashed_long_line_loses_nothing_and_every_part_fits() -> None:
    text = "wait " + " ".join("word%d" % i for i in range(120))
    lines = messages.not_orders(text)
    assert not obeyed(lines) and all(len(line) <= chat.MOST for line in lines)
    assert " ".join(line.removeprefix(messages.NOT_A_COMMAND) for line in lines) == text


def test_the_parts_keep_their_order_ahead_of_what_waits() -> None:
    m = Recorder()
    m.outbox = collections.deque([(9, "Bob", "waiting", 0.0)])
    m.send(5, "Hero", "x" * 199 + " stop", first=True)
    assert m.queued_texts() == ["x" * 199, "- stop", "waiting"]
