"""`wait_text` in a script: the next line the game speaks, announces or shows in the chat that holds a
text. Private messages are never read: they are not among these lines (the Messenger has them)."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

from .. import chat, jsonio
from ..clock import clock_for
from ..link import AgentError
from .bot import Bot

SOURCES = ("game", "chat", "all")     # from=: the game's own lines, the players' chat lines, or both
LOOK = 0.1                            # seconds between two looks: the agent keeps only 40 spoken lines
Heard = tuple[str, str]               # (the line, where: "said", "notice" or a chat room's name)


class Unreadable(Exception):
    """This game's agent can't give the game's lines (an older one)."""


def _read(b: Bot, request: str) -> dict[str, Any]:
    try:
        got = b.a.json(request)
    except AgentError as e:
        if str(e) != "bad reply":       # a lost link is the run's to handle
            raise
        raise Unreadable() from None
    if not jsonio.is_object(got) or "error" in got:
        raise Unreadable()
    return got


def _rows(got: dict[str, Any], key: str) -> list[dict[str, Any]]:
    rows = got.get(key)
    return [row for row in rows if jsonio.is_object(row)] if jsonio.is_array(rows) else []


class Listener:
    """The lines that arrive from the moment it is made. where: one of SOURCES; rooms: a chat
    channel's number -> its name in a script; me and sent: our character and the chat lines the
    script itself wrote, never heard back."""

    def __init__(self, b: Bot, where: str, rooms: Mapping[int, str], me: str, sent: Collection[str]) -> None:
        self.b, self.where, self.rooms = b, where, rooms
        self.me, self.sent = me.casefold(), sent
        self.said = int(_read(b, "said 0").get("now", 0) or 0) if where != "chat" else 0
        self.chat = int(_read(b, "chat 0").get("last", 0) or 0)

    def new(self) -> list[Heard]:
        return self._spoken() + self._written()

    def _spoken(self) -> list[Heard]:
        if self.where == "chat":
            return []
        out: list[Heard] = []
        for row in _rows(_read(self.b, "said %d" % self.said), "said"):
            self.said = max(self.said, int(row.get("t", 0) or 0))
            out.append((str(row.get("text") or "").strip(), "said"))
        return [(line, where) for line, where in out if line]

    def _written(self) -> list[Heard]:
        got = _read(self.b, "chat %d" % self.chat)
        self.chat = int(got.get("last", self.chat) or self.chat)
        out: list[Heard] = []
        for row in _rows(got, "chat"):
            line = str(row.get("text") or "").strip()
            name = str(row.get("name") or "")
            channel = chat.channel_of(int(row.get("channel", -1)))
            if not line:                    # a voice message
                continue
            if channel == chat.NOTICE and not name:     # the game's own: no player writes on these numbers
                if self.where != "chat":
                    out.append((line, "notice"))
            elif self.where != "game" and not self._ours(name, line):
                out.append((line, "notice" if channel == chat.NOTICE else self.rooms[int(channel)]))
        return out

    def _ours(self, name: str, line: str) -> bool:
        return name.casefold() == self.me if name else line in self.sent


def wait(listener: Listener, pattern: str, seconds: float) -> Heard | None:
    """The first new line holding pattern (letter case aside), or None after seconds. Stop and Pause
    work all along."""
    b = listener.b
    end = clock_for(b).time() + seconds
    while True:
        b.check()
        for line, where in listener.new():
            if re.search(pattern, line, re.I):
                return line, where
        left = end - clock_for(b).time()
        if left <= 0:
            return None
        b.sleep(min(LOOK, left))
