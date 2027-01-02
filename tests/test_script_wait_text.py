"""`wait_text` in a script: the next line the game speaks or announces (from=chat|all: the players'
chat too) holding a text. Only lines from after the script reached it, never our own chat, never a
private message."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Clock, as_bot

from test_script import FakeBot, FakeLink
from unclefarmer.engine import script
from unclefarmer.engine.bot import Stopped
from unclefarmer.link import AgentError

GLOBAL, TEAM, NEWS = 0, 12, 34          # incoming channel numbers (a player's is three times 0..6)


class Game(FakeLink):
    """`said`, `chat` and `say` as the agent answers them. later: what arrives after each sleep."""

    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.clock = clock
        self.spoken: list[tuple[int, str]] = []
        self.written: list[dict[str, Any]] = []
        self.later: list[tuple[str, int, str, str]] = []        # ("said" | "chat", channel, name, text)
        self.requests: list[str] = []
        self.no_chat = False
        self.t = 100

    def speak(self, text: str) -> None:
        self.t += 1
        self.spoken.append((self.t, text))

    def write(self, channel: int, name: str, text: str) -> None:
        self.written.append({"n": len(self.written) + 1, "channel": channel, "name": name, "text": text})

    def arrive(self) -> None:
        for kind, channel, name, text in self.later:
            if kind == "said":
                self.speak(text)
            else:
                self.write(channel, name, text)
        self.later = []

    def json(self, line: str) -> Any:
        word, _sp, after = line.partition(" ")
        self.requests.append(line)
        if word == "said":
            return {"now": self.t, "said": [{"t": t, "text": x} for t, x in self.spoken[-40:] if t > int(after)]}
        if word == "chat":
            if self.no_chat:
                raise AgentError("bad reply")               # an old agent answers an error in words
            return {"ok": True, "last": len(self.written), "chat": self.written[int(after):]}
        return super().json(line)

    def send(self, line: str) -> str:
        return "sent"


class Bot(FakeBot):
    def __init__(self) -> None:
        super().__init__()
        self.clock = Clock()
        self.a = Game(self.clock)
        self.mev = dict(self.mev, name="Hero", side=7)

    def sleep(self, seconds: float) -> None:
        super().sleep(seconds)
        self.clock.advance(seconds)
        self.a.arrive()


def run(b: Bot, text: str) -> script.Runner:
    r = script.Runner(as_bot(b), text)
    r.run()
    return r


def got(r: script.Runner) -> tuple[bool, str, str]:
    return r.vars["text_received"], r.vars["text_line"], r.vars["text_channel"]


def test_a_spoken_line_that_holds_the_text_ends_the_wait() -> None:
    b = Bot()
    b.a.later = [("said", 0, "", "Requirements NOT met")]
    r = run(b, 'wait_text "requirements not met"')
    assert got(r) == (True, "Requirements NOT met", "said")


def test_only_lines_from_after_the_line_started_count_and_it_times_out() -> None:
    b = Bot()
    b.a.speak("deposited")
    b.a.write(NEWS, "", "deposited")
    start = b.clock.time()
    r = run(b, 'wait_text "deposited" timeout=5\nsay [{text_line}] {text_received}')
    assert got(r) == (False, "", "") and b.clock.time() - start == pytest.approx(5)
    assert ("[] False", True) in b.logs


def test_the_games_announcements_count_and_players_do_not() -> None:
    b = Bot()
    b.a.later = [("chat", GLOBAL, "Bob", "the chest is open"), ("chat", TEAM, "", "the chest is open"),
                 ("chat", NEWS, "Bob", "the chest is open"), ("chat", NEWS, "", "The chest is open")]
    r = run(b, 'wait_text "chest is open"')
    assert got(r) == (True, "The chest is open", "notice")


@pytest.mark.parametrize("where, channel, said_in", [("chat", TEAM, "team"), ("all", GLOBAL, "global"),
                                                     ("all", 18, "private")])
def test_from_chat_and_all_hear_players(where: str, channel: int, said_in: str) -> None:
    b = Bot()
    b.a.later = [("chat", channel, "Bob", "come here")]
    r = run(b, "wait_text come from=%s" % where)
    assert got(r) == (True, "come here", said_in)


def test_from_chat_hears_no_game_line_and_from_all_does() -> None:
    b = Bot()
    b.a.later = [("said", 0, "", "ready"), ("chat", NEWS, "", "ready")]
    assert got(run(b, "wait_text ready from=chat timeout=2"))[0] is False
    assert "said 0" not in b.a.requests
    b = Bot()
    b.a.later = [("said", 0, "", "ready")]
    assert got(run(b, "wait_text ready from=all"))[2] == "said"


def test_our_own_chat_lines_are_not_heard_back() -> None:
    b = Bot()
    # the server gives our line back under our name; a name the game can't show comes back empty
    b.a.later = [("chat", TEAM, "HERO", "who is ready"), ("chat", TEAM, "", "who is ready")]
    r = run(b, 'chat team who is ready\nwait_text "ready" from=chat timeout=2')
    assert got(r)[0] is False
    b.a.later = [("chat", TEAM, "Bob", "who is ready")]          # another player's same words count
    r = run(b, 'chat team who is ready\nwait_text "ready" from=chat timeout=2')
    assert got(r)[:2] == (True, "who is ready")


def test_a_pattern() -> None:
    b = Bot()
    b.a.later = [("said", 0, "", "you got 120 arnebia")]
    assert got(run(b, "wait_text /got [0-9]+ Arnebia/ timeout=9"))[0] is True


def test_a_second_wait_forgets_the_first() -> None:
    b = Bot()
    b.a.later = [("said", 0, "", "one")]
    r = run(b, "wait_text one timeout=2\nwait_text two timeout=2")
    assert got(r) == (False, "", "")


def test_more_lines_than_the_game_keeps_are_read_as_they_come() -> None:
    b = Bot()
    seen: list[int] = []

    def sleep(seconds: float) -> None:
        b.clock.advance(seconds)
        seen.append(len(seen))
        for i in range(30):                                  # 60 lines in two looks, 40 kept
            b.a.speak("wanted" if len(seen) == 1 and i == 0 else "noise %d %d" % (len(seen), i))
    b.sleep = sleep                                          # type: ignore[method-assign]
    assert got(run(b, "wait_text wanted timeout=5"))[0] is True


def test_stop_ends_the_wait() -> None:
    b = Bot()
    calls = {"n": 0}

    def check() -> None:
        calls["n"] += 1
        if calls["n"] == 5:
            raise Stopped("stopped")
    b.check = check                                          # type: ignore[method-assign]
    with pytest.raises(Stopped):
        run(b, "wait_text never timeout=600")


def test_an_agent_that_cannot_read_the_lines_stops_the_script_saying_so() -> None:
    b = Bot()
    b.a.no_chat = True
    with pytest.raises(Stopped, match="can't be read"):
        run(b, "wait_text hello")


def test_a_lost_link_is_the_runs_to_handle() -> None:
    b = Bot()

    def lost(line: str) -> Any:
        raise AgentError("closed")
    b.a.json = lost                                          # type: ignore[method-assign]
    r = script.Runner(as_bot(b), "wait_text hello")
    with pytest.raises(AgentError, match="closed"):
        r.step(r.main[0])


@pytest.mark.parametrize("line, pattern, where, secs", [
    ('wait_text "hello"', "hello", "game", 30.0),
    ("wait_text hello there from=all timeout=90", r"hello\ there", "all", 90.0),
    ('wait_text "say from=chat"', r"say\ from=chat", "game", 30.0),
    ('wait_text "it\'s here" FROM=Chat', r"it's\ here", "chat", 30.0),
    ("wait_text /a b|c/ timeout=5", "a b|c", "game", 5.0),
    ('wait_text "a #1 prize"', r"a\ \#1\ prize", "game", 30.0),
])
def test_how_a_wait_text_line_is_read(line: str, pattern: str, where: str, secs: float) -> None:
    opts = script.parse(line)[0][0].opts
    assert (opts["pattern"], opts["where"], opts["secs"]) == (pattern, where, secs)


@pytest.mark.parametrize("line", [
    "wait_text", 'wait_text ""', 'wait_text "  "', "wait_text from=chat", 'wait_text "a" form=chat',
    "wait_text a from=pm", "wait_text a from=", "wait_text a from=chat from=game", "wait_text a timeout=0",
    "wait_text a timeout=soon", "wait_text a timeout=99999999", "wait_text /(/", 'wait_text "unclosed',
    "wait_text hello form=chat", "wait_text /#1 prize/", "wait_text /open"])
def test_a_wrong_wait_text_is_said_when_the_script_is_read(line: str) -> None:
    assert script.check(line) is not None


def test_the_names_are_known_and_an_older_scripts_own_still_win() -> None:
    assert script.check("say {text_line} {text_channel}\nif text_received\nend") is None
    r = run(Bot(), 'set text_line = "mine"\nset v = text_line')
    assert r.vars["v"] == "mine"


class Answering(Bot):
    """The game answers a command before the script goes on to the next line."""

    def __init__(self, answer: str = "Requirements not met") -> None:
        super().__init__()
        self.answer = answer

    def choose(self, pattern: str, row: str | None = None, keys: bool = False) -> dict[str, Any]:
        self.a.speak(self.answer)
        return {}

    def talk(self, name: str, at: Any = None, stand: Any = None) -> bool:
        self.a.speak(self.answer)
        return True

    def use_item(self, name: str) -> bool:
        self.a.speak(self.answer)
        return True

    def key(self, k: str, ms: int = 60) -> None:
        self.a.speak(self.answer)

    def hold(self, k: str) -> None:
        self.a.speak(self.answer)

    def let_go(self, k: str | None = None) -> None:
        pass


NOT_MET = 'wait_text "requirements not met" timeout=2'


@pytest.mark.parametrize("command", ["choose Buy", "talk Bob", "use red potion", "key j", "hold j 1"])
def test_the_answer_to_the_command_just_before_is_not_missed(command: str) -> None:
    b = Answering()
    assert got(run(b, "%s\n%s" % (command, NOT_MET))) == (True, "Requirements not met", "said")


def test_lines_between_the_command_and_the_wait_keep_the_answer() -> None:
    b = Answering()
    r = run(b, "choose Buy\nwait 1\nset tries = 1\nsay hi\nif tries == 1\n  %s\nend" % NOT_MET)
    assert got(r)[0] is True
    b = Answering()
    assert got(run(b, "repeat 1\n  choose Buy\nend\n%s" % NOT_MET))[0] is True
    b = Answering()
    assert got(run(b, "sub buy\n  choose Buy\nend\ncall buy\n%s" % NOT_MET))[0] is True


def test_what_was_said_before_the_command_does_not_count() -> None:
    b = Answering("bought")
    b.a.speak("Requirements not met")
    assert got(run(b, "choose Buy\n%s" % NOT_MET)) == (False, "", "")


def test_another_command_in_between_forgets_the_answer() -> None:
    b = Answering()
    assert got(run(b, "choose Buy\nfarm minutes=1\n%s" % NOT_MET))[0] is False
    assert got(run(Answering(), "choose Buy\nwalk 3 4\n%s" % NOT_MET))[0] is False


def test_a_second_wait_goes_on_from_the_line_the_first_found() -> None:
    b = Answering()
    b.choose = lambda pattern, row=None, keys=False: (b.a.speak("one"), b.a.speak("two")) and {}   # type: ignore
    r = run(b, 'choose Buy\nwait_text one timeout=2\nset first = text_line\nwait_text two timeout=2\n'
               'set second = text_line\nwait_text one timeout=2')
    assert (r.vars["first"], r.vars["second"], got(r)[0]) == ("one", "two", False)


def test_a_chat_line_of_the_same_look_is_left_for_the_next_wait() -> None:
    b = Bot()
    b.a.later = [("said", 0, "", "one"), ("chat", NEWS, "", "two")]
    r = run(b, 'wait_text one timeout=2\nset first = text_line\nwait_text two timeout=2')
    assert (r.vars["first"], got(r)) == ("one", (True, "two", "notice"))


def test_chat_lines_since_the_command_count_and_ours_do_not() -> None:
    b = Answering()
    b.choose = lambda pattern, row=None, keys=False: (b.a.write(TEAM, "Bob", "ready"),   # type: ignore
                                                      b.a.write(TEAM, "Hero", "go")) and {}
    r = run(b, 'choose Buy\nwait_text ready from=chat timeout=2\nset first = text_line\n'
               'wait_text go from=chat timeout=2')
    assert (r.vars["first"], got(r)[0]) == ("ready", False)


def test_a_script_with_no_wait_text_reads_no_lines() -> None:
    b = Answering()
    run(b, "choose Buy\nkey j")
    assert b.a.requests == []


def test_a_wait_text_in_a_block_listens_too() -> None:
    for script_text in ("choose Buy\nif 1 == 1\n  %s\nend", "choose Buy\ncall w\nsub w\n  %s\nend"):
        assert got(run(Answering(), script_text % NOT_MET))[0] is True, script_text


def test_an_agent_that_cannot_read_the_lines_still_runs_the_command_before() -> None:
    b = Answering()
    b.a.no_chat = True
    with pytest.raises(Stopped, match="can't be read"):
        run(b, "choose Buy\nwait_text x")


def test_wait_text_moves_nobody() -> None:
    assert "wait_text" in script.MOVE_NOBODY
