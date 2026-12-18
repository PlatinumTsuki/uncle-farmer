# pyright: reportPrivateUsage=false
# White-box tests: they check this module's internal helpers (leading-underscore names) directly.
"""The agent link protocol: finding a live agent, the auth handshake, one line per request.

Most tests replace socket.create_connection with a scripted fake. The socket-thread tests below
exercise the same bytes over a real loopback connection, including failures the game cannot easily
produce on demand: a refused secret, a connection closed after auth and a garbled reply.
"""

from __future__ import annotations

import os
import socket
import threading

import pytest

from unclefarmer import link
from pathlib import Path
from conftest import failing, stand_in
from typing import Any
from typing import NoReturn


class Sock:
    """A fake connection: sendall records what we wrote, recv hands back scripted bytes."""

    def __init__(self, replies: list[bytes]) -> None:
        self.replies = list(replies)
        self.sent: list[bytes] = []
        self.closed = False
        self.options: list[tuple[int, int, int]] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(data)

    def setsockopt(self, level: int, opt: int, value: int) -> None:
        self.options.append((level, opt, value))

    def recv(self, n: int) -> bytes:
        return self.replies.pop(0) if self.replies else b""

    def close(self) -> None:
        self.closed = True


class FakeAgent:
    """A tiny socket server speaking the agent's auth/one-line protocol."""

    def __init__(self, secret: str="sec", replies: list[bytes] | tuple[()]=()) -> None:
        self.secret = secret
        self.replies = list(replies)
        self.seen: list[bytes] = []
        self.conn = None
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((link.HOST, 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            self.conn, _ = self.server.accept()
        except OSError:
            return
        try:
            with self.conn.makefile("rb") as incoming:
                first = incoming.readline()
                if first != ("auth " + self.secret + "\n").encode("utf-8"):
                    self.conn.sendall(b"refused\n")
                    return
                self.conn.sendall(b"ok\n")
                for line in incoming:
                    self.seen.append(line)
                    if not self.replies:
                        return
                    self.conn.sendall(self.replies.pop(0))
        except OSError:
            pass
        finally:
            try:
                self.conn.close()
            except OSError:
                pass

    def __enter__(self) -> FakeAgent:
        return self

    def __exit__(self, *exc: object) -> None:
        self.server.close()
        self.thread.join(2)


def port_file(run: Path, pid: int, port: int, secret: str, mtime: int) -> Path:
    p = run / ("agent.%d.port" % pid)
    p.write_text("%d %d %s" % (port, pid, secret), encoding="utf-8")
    os.utime(p, (mtime, mtime))
    return p


def patch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sock: Sock, live: tuple[int]=(1,)) -> Sock:
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: pid in live))
    monkeypatch.setattr(link.socket, "create_connection", stand_in(link.socket.create_connection, lambda address, timeout=None: sock))
    return sock


# ---------------------------------------------------------------- finding agents
def test_agents_reads_the_newest_first(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: pid in (1, 2)))
    port_file(tmp_path, 1, 17311, "aa", 1000)
    port_file(tmp_path, 2, 17312, "bb", 2000)
    (tmp_path / "agent.x.port").write_text("nonsense", encoding="utf-8")
    port_file(tmp_path, 9, 17319, "dead", 3000)          # not alive: left out
    assert link.agents() == [(17312, 2, "bb"), (17311, 1, "aa")]


def test_agents_without_a_run_folder(tmp_path: Path) -> None:
    assert link.agents(str(tmp_path / "missing")) == []


# ---------------------------------------------------------------- the handshake
def test_auth_then_one_line_per_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n", b'{"ok":true,"n":5}\n'])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    assert (a.port, a.pid) == (17311, 1)
    assert a.json("mem") == {"ok": True, "n": 5}
    assert sock.sent == [b"auth sec\n", b"mem\n"]        # the secret stays on the port file, not self


def test_what_the_game_says_is_never_put_through_the_language_table(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    # `said` comes from the server before any language pack; `mem` is what the pack made of it
    def shout(data: object) -> object:
        return {"translated": data}
    monkeypatch.setattr(link.gamelang, "english", shout)
    sock = Sock([b"ok\n", b'{"now":5,"said":[{"t":4,"text":"Level 5"}]}\n', b'{"ok":true}\n', b'{"ok":true}\n'])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    assert a.json("said 0") == {"now": 5, "said": [{"t": 4, "text": "Level 5"}]}
    assert a.json("mem self") == {"translated": {"ok": True}}
    assert a.json("menu") == {"translated": {"ok": True}}      # its rows are named as the client shows them


def test_a_leftover_line_is_reused_before_asking_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\nextra\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    assert a.send("x") == "extra"
    assert sock.replies == []


def test_a_bad_secret_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"no\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    with pytest.raises(link.AgentError, match="refused"):
        link.AgentLink()
    assert sock.closed is True


def test_a_connection_says_do_not_delay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    link.AgentLink()
    assert sock.options == [(link.socket.IPPROTO_TCP, link.socket.TCP_NODELAY, 1)]


def test_a_closed_connection_is_an_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n", b""])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    with pytest.raises(link.AgentError, match="closed"):
        a.send("x")


def test_no_game_yet(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    monkeypatch.setattr(link.socket, "create_connection", stand_in(link.socket.create_connection, failing("connected")))
    with pytest.raises(link.AgentError, match="no_game"):
        link.AgentLink()


def test_connection_refused_is_left_to_the_caller(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def refuse(addr: tuple[str, int], timeout: float | None = None) -> NoReturn:
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    monkeypatch.setattr(link.socket, "create_connection", refuse)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    with pytest.raises(ConnectionRefusedError):
        link.AgentLink()


def test_the_pid_picks_its_own_game(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n"])
    seen: list[tuple[str | None, bytes | str | int | None]] = []
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: pid in (1, 2)))
    monkeypatch.setattr(link.socket, "create_connection",
                        stand_in(link.socket.create_connection, lambda address, timeout=None: seen.append(address) or sock))
    port_file(tmp_path, 1, 17311, "aa", 1000)
    port_file(tmp_path, 2, 17312, "bb", 2000)
    a = link.AgentLink(pid=2)
    assert a.pid == 2 and seen == [("127.0.0.1", 17312)]


def test_the_link_only_ever_dials_this_computer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The agent hands out keys and chat to whoever connects: the app talks to it on 127.0.0.1 alone
    (the agent binds there too, AgentTests' theStateServerListensOnLoopbackOnly). Written out, not
    read from link.HOST, so a changed address fails here instead of being followed."""
    assert link.HOST == "127.0.0.1"
    sock = Sock([b"ok\n"])
    seen: list[tuple[str | None, bytes | str | int | None]] = []
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: pid == 1))
    monkeypatch.setattr(link.socket, "create_connection",
                        stand_in(link.socket.create_connection, lambda address, timeout=None: seen.append(address) or sock))
    port_file(tmp_path, 1, 17311, "aa", 1000)
    link.AgentLink()
    assert seen == [("127.0.0.1", 17311)]


def test_close_swallows_an_error_and_the_context_manager_closes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    with link.AgentLink() as a:
        assert a.pid == 1
    assert sock.closed is True

    class BadClose(Sock):
        def close(self) -> None:
            raise OSError("already gone")

    bad = BadClose([b"ok\n"])
    patch(monkeypatch, tmp_path, bad)
    link.AgentLink().close()                             # no exception


def test_json_rejects_a_bad_reply(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n", b"not json\n"])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    with pytest.raises(link.AgentError, match="bad reply"):   # a link problem, not a bot bug
        link.AgentLink().json("mem")


# ---------------------------------------------------------------- games
class StubAgent:
    def __init__(self, pid: int | None=None, timeout: float=10) -> None:
        self.pid = pid

    def __enter__(self) -> StubAgent:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def json(self, line: str) -> dict[str, Any]:
        return {"ok": True, "self": {"name": "Hero"}, "map": {"name": "Town"}}


def test_games_names_every_live_game(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "agents", stand_in(link.agents, lambda run_dir=None: [(17311, 1, "s"), (17312, 2, "t")]))
    monkeypatch.setattr(link, "AgentLink", StubAgent)
    assert link.games() == [(1, "Hero", "Town"), (2, "Hero", "Town")]


def test_discovery_creates_the_character_log_before_a_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class SignedIn(StubAgent):
        def json(self, line: str) -> dict[str, Any]:
            if line == "server":
                return {"chosen_server": self.pid}
            return {"ok": True, "self": {"name": "Hero", "id": 1001, "class": 5}, "map": {"name": "Town"}}

    monkeypatch.setattr(link.paths, "LOGS", str(tmp_path / "logs"))
    monkeypatch.setattr(link, "agents", stand_in(link.agents, lambda run_dir=None: [(17311, 1, "s"), (17312, 2, "t")]))
    monkeypatch.setattr(link, "AgentLink", SignedIn)
    assert link.games() == [(1, link.settings.character_profile("Hero", 1001, "S1"), "Town"),
                            (2, link.settings.character_profile("Hero", 1001, "S2"), "Town")]
    for server in ("s1", "s2"):
        assert (tmp_path / "logs" / "chars" / server / "elf/1001/Hero.log").is_file()


def test_games_ignores_a_stale_port_record_that_will_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    class Bad(StubAgent):
        def json(self, line: str) -> Any:
            raise link.AgentError("closed")

    monkeypatch.setattr(link, "agents", stand_in(link.agents, lambda run_dir=None: [(17311, 1, "s")]))
    monkeypatch.setattr(link, "AgentLink", Bad)
    assert link.games() == []


def test_games_leaves_an_unlogged_in_game_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    class NotOk(StubAgent):
        def json(self, line: str) -> Any:
            return {"ok": False}

    monkeypatch.setattr(link, "agents", stand_in(link.agents, lambda run_dir=None: [(17311, 1, "s")]))
    monkeypatch.setattr(link, "AgentLink", NotOk)
    assert link.games() == [(1, None, None)]


# ---------------------------------------------------------------- real loopback socket
def _server_file(tmp_path: Path, server: FakeAgent, secret: str) -> None:
    port_file(tmp_path, 1, server.port, secret, 1000)


def test_real_socket_auth_and_one_line_per_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    with FakeAgent(replies=[b'{"ok":true,"n":5}\n']) as server:
        _server_file(tmp_path, server, "sec")
        with link.AgentLink(run_dir=str(tmp_path)) as a:
            assert a.json("mem") == {"ok": True, "n": 5}
        assert server.seen == [b"mem\n"]


def test_real_socket_refuses_a_wrong_secret(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    with FakeAgent(secret="right") as server:
        _server_file(tmp_path, server, "wrong")
        with pytest.raises(link.AgentError, match="refused"):
            link.AgentLink(run_dir=str(tmp_path))
        server.thread.join(2)             # the server answered and hung up


def test_real_socket_closed_after_auth_is_a_link_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    with FakeAgent(replies=[]) as server:
        _server_file(tmp_path, server, "sec")
        a = link.AgentLink(run_dir=str(tmp_path))
        try:
            with pytest.raises(link.AgentError, match="closed"):
                a.send("mem")
        finally:
            a.close()


def test_real_socket_garbled_reply_is_a_bad_reply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: True))
    with FakeAgent(replies=[b"this is not json\n"]) as server:
        _server_file(tmp_path, server, "sec")
        a = link.AgentLink(run_dir=str(tmp_path))
        try:
            with pytest.raises(link.AgentError, match="bad reply"):
                a.json("mem")
        finally:
            a.close()


def test_a_request_that_times_out_ends_the_link_instead_of_reading_the_next_answer_late(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    class SlowSock(Sock):
        def recv(self, n: int) -> bytes:
            if len(self.sent) == 2:
                raise TimeoutError("timed out")       # the game took longer than the timeout
            return super().recv(n)

    sock = SlowSock([b"ok\n", b'{"late": "the bag"}\n'])
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    with pytest.raises(link.AgentError, match="timed out"):
        a.send("mem bag")
    assert sock.closed
    with pytest.raises(link.AgentError, match="timed out"):
        a.send("mem self")                 # never the late answer to "mem bag" as our HP
    assert sock.sent == [b"auth sec\n", b"mem bag\n"]


def test_a_connection_closed_mid_reply_stays_closed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = Sock([b"ok\n", b'{"half'])           # then the socket ends
    patch(monkeypatch, tmp_path, sock)
    port_file(tmp_path, 1, 17311, "sec", 1000)
    a = link.AgentLink()
    with pytest.raises(link.AgentError, match="closed"):
        a.send("mem")
    sock.replies = [b'"rest"}\n']
    with pytest.raises(link.AgentError):
        a.send("ping")


# ---------------------------------------------------------------- who is in a game, from the game itself
@pytest.mark.parametrize("answer, expected", [
    ({"ok": True, "self": {"name": "Hero"}, "map": {"name": "Town"}}, (True, "Hero")),
    ({"ok": False, "error": "noplayer: id 0 not in the entity map"}, (True, None)),       # logged out
    ({"ok": False, "error": "noworld: the game's connection is closed"}, (True, None)),   # login screen
    ({"ok": False, "error": "noplayer: id 27378 not in the entity map"}, (False, None)),  # changing map
    ({"ok": False, "error": "noworld: entity map is null"}, (False, None)),               # mid-change
    ({"ok": False, "error": "noworld: not logged in"}, (True, None)),                      # no world yet
    ({"ok": False, "error": "failed: something"}, (False, None)),
    ({"ok": True}, (False, None)),                                                        # no self
])
def test_who_is_in_a_game_comes_from_the_game_itself(monkeypatch: pytest.MonkeyPatch, answer: dict[str, Any],
                                                    expected: tuple[bool, str | None]) -> None:
    asked: list[str] = []

    class Game(StubAgent):
        def json(self, line: str) -> Any:
            asked.append(line)
            return answer

    monkeypatch.setattr(link, "AgentLink", Game)
    assert link.character_in(7) == expected and asked[0] == "mem state"      # (then "server", for the key)


def test_who_is_in_a_game_that_doesn_t_answer_is_not_known(monkeypatch: pytest.MonkeyPatch) -> None:
    class Gone(StubAgent):
        def json(self, line: str) -> Any:
            raise link.AgentError("closed")

    monkeypatch.setattr(link, "AgentLink", Gone)
    assert link.character_in(7) == (False, None)


# ---------------------------------------------------------------- answers and files that are not what they should be
def test_agents_skips_a_port_file_the_game_removed_while_it_was_read(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    monkeypatch.setattr(link.paths, "AGENT_RUN", str(tmp_path))
    monkeypatch.setattr(link, "_alive", stand_in(link._alive, lambda pid: pid in (1, 2)))
    port_file(tmp_path, 1, 17311, "aa", 1000)
    port_file(tmp_path, 2, 17312, "bb", 2000)
    real = link.os.path.getmtime

    def getmtime(path: str) -> float:
        if path.endswith("agent.2.port"):
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(link.os.path, "getmtime", getmtime)
    assert link.agents() == [(17311, 1, "aa")]


@pytest.mark.parametrize("answer", [[], None, {"ok": True, "self": {"id": 1}, "map": {"name": "Town"}},
                                    {"ok": True, "self": {"name": "Hero"}, "map": {}}])
def test_games_lists_a_game_whose_answer_is_not_a_reading_as_nobody_in(monkeypatch: pytest.MonkeyPatch,
                                                                      answer: Any) -> None:
    class Odd(StubAgent):
        def json(self, line: str) -> Any:
            return answer

    monkeypatch.setattr(link, "agents", stand_in(link.agents, lambda run_dir=None: [(17311, 1, "s")]))
    monkeypatch.setattr(link, "AgentLink", Odd)
    assert link.games() == [(1, None, None)]


def test_who_is_in_a_game_that_answers_with_no_object_is_not_known(monkeypatch: pytest.MonkeyPatch) -> None:
    class Odd(StubAgent):
        def json(self, line: str) -> Any:
            return []

    monkeypatch.setattr(link, "AgentLink", Odd)
    assert link.character_in(7) == (False, None)
