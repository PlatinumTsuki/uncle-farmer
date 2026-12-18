"""A pretend game for the reproduction tests of the spending defects (Potion Maker, script
"market buy", Equipment Enhancer). Only the link to the game is pretended: the Bot and the tools are
the real ones. Walking to an NPC is the one other thing stood in (town.visit, enter_gang, talk):
they put that NPC's menu on the screen.

The menus have the shape the game showed: the gang Pharmacist (recording of 2026-11-21), the player
market (tests/test_market.PretendMarket), the Forger (2026-11-28: one row per piece, command
[2, uid, 0, 0]; "start forging" [3, uid, fee, 0, 0]; worn pieces are listed too, and choosing one is answered
"The equipment you are wearing cannot be enhanced", 2026-12-17), and the equipment names as the game's own
code builds them (class game.I: "{forge} {name}; {quality}", forge by the enhancement level).

"""

from __future__ import annotations

import threading
import zlib
from typing import Any

from conftest import Clock
from test_market import PretendMarket
from unclefarmer.engine import potionmaker as pm
from unclefarmer.engine.bot import Bot
from unclefarmer import settings


FEE = 608
FORGE = {5: "Refined", 6: "Refined", 7: "Refined", 8: "Great", 9: "Great", 10: "Epic", 11: "Heavenly",
         12: "Blessed"}                        # game.I's table (javap): the word before the name


class World:
    """The screen, the bag, the equipment and the sheet; and the link the bot talks to."""

    def __init__(self, bag: dict[str, int] | None = None, lots: dict[int, list[dict[str, Any]]] | None = None) -> None:
        self.market = PretendMarket(lots or {})
        self.market.bag = dict(bag or {})          # one bag: a purchase lands in it
        self.screen: tuple[Any, ...] | None = None
        self.gear: list[dict[str, Any]] = []       # mem equipment's rows, in the Forger's order
        self.maxload = 0
        self.weights: dict[str, float] = {}
        self.forged: list[int] = []
        self.made: list[str] = []
        self.fail = False                          # the next forge tries fail

    @property
    def bag(self) -> dict[str, int]:
        return self.market.bag

    # ---- menus
    def top(self) -> dict[str, Any] | None:
        s = self.screen
        if s is None:
            return None
        if s[0] == "market":
            return self.market.top()
        rows: list[dict[str, Any]] = getattr(self, "_" + s[0])(s)
        grid = [[r] for r in rows]
        return {"row": 0, "col": 0, "rows": grid, "sig": zlib.crc32(repr((s, grid)).encode()) & 0x7FFFFFFF}

    @staticmethod
    def e(*words: str, cmd: list[int] | None = None) -> dict[str, Any]:
        return {"flags": 12, "options": list(words), "cmd": cmd or []}

    def _pharmacist(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [self.e("Make Medicine", cmd=[1]), self.e("Fuse Medicine", cmd=[2])]

    def _recipes(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [self.e("synthesize %d %s" % (r.makes, r.name),
                       "needs " + "".join("%d %s" % (k, m) for m, k in r.needs.items()), cmd=[1, r.id])
                for r in pm.RECIPES]

    def _recipe(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        r = pm.BY_NAME[s[1]]
        return [self.e("synthesize %d %s; cost %d arnebia" % (r.makes, r.name, FEE)), self.e("start synthesis", cmd=[3])]

    def _forger(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [self.e("enhance equipment", cmd=[1]), self.e("smelt equipment", cmd=[8])]

    def _forge_list(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [self.e(" ".join([FORGE.get(g["p"], ""), g["name"]]) + ";rare ", "enhancement level: %d" % g["p"],
                       cmd=[2, g["uid"], 0, 0]) for g in self.gear]

    def _forge_refused(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        return [self.e("The equipment you are wearing cannot be enhanced")]     # the Forger's answer to a worn piece

    def _forge_page(self, s: tuple[Any, ...]) -> list[dict[str, Any]]:
        g = next(g for g in self.gear if g["uid"] == s[1])
        return [self.e("forging %s; Enhancement level increased from %d to %d, requires 1 Level 5 Equipment Enhance "
                       "Crystal, costs 100 arnebia" % (g["name"], g["p"], g["p"] + 1)),
                self.e("75.0% success rate"), self.e("start forging", cmd=[3, g["uid"], 100, 0, 0])]

    def choose(self, r: int, c: int, sig: int) -> str:
        top = self.top()
        if top is None or top.get("sig") != sig:
            return "refused: the menu changed since it was read"
        assert self.screen is not None
        if self.screen[0] == "market":
            return self.market.choose(r, c, sig)
        e: dict[str, Any] = top["rows"][r][c]
        words = str(e["options"][0])
        cmd: list[int] = e["cmd"]
        kind = self.screen[0]
        if kind == "pharmacist" and words == "Make Medicine":
            self.screen = ("recipes",)
        elif kind == "recipes":
            self.screen = ("recipe", words.split(" ", 2)[2].lower())
        elif kind == "recipe" and words == "start synthesis":
            self._make(self.screen[1])
            self.screen = None
        elif kind == "forger" and words == "enhance equipment":
            self.screen = ("forge_list",)
        elif kind == "forge_list":
            worn = any(g["uid"] == cmd[1] and g["equipped"] == 1 for g in self.gear)
            self.screen = ("forge_refused",) if worn else ("forge_page", cmd[1])
        elif kind == "forge_page" and words == "start forging":
            self._forge(cmd[1])
            self.screen = None
        return "chosen %d %d" % (r, c)

    def _make(self, name: str) -> None:
        r = pm.BY_NAME[name]
        if any(self.bag.get(m, 0) < k for m, k in r.needs.items()):
            self.market.say("not enough materials")
            return
        for m, k in r.needs.items():
            self.bag[m] -= k
        self.bag["Arnebia"] -= FEE
        self.bag[r.name] = self.bag.get(r.name, 0) + r.makes
        self.made.append(r.name)

    def _forge(self, uid: int) -> None:
        g = next(g for g in self.gear if g["uid"] == uid)
        self.forged.append(uid)
        self.bag["Level 5 Equipment Enhance Crystal"] -= 1
        self.bag["Arnebia"] -= 100
        g["p"] += -1 if self.fail else 1


class Link:
    pid = 4242

    def __init__(self, w: World) -> None:
        self.w = w

    def send(self, line: str) -> str:
        words = line.split()
        if words[0] == "choose":
            return self.w.choose(int(words[1]), int(words[2]), int(words[3]))
        if words[0] == "number":
            return self.w.market.number(int(words[1]))
        if line.startswith("ask sheet"):
            return "asked"
        if words[0] == "key":
            if words[1] == "esc":
                self.w.screen = None
            return "tapped"
        return "error: " + line

    def json(self, line: str) -> Any:
        w, words = self.w, line.split()
        if line == "dialog":
            top = w.top()
            return {"ok": True, "open": 1 if top else 0, "top": top}
        if line == "mem bag":
            return [{"name": n, "count": k} for n, k in w.bag.items() if k]
        if line == "mem equipment":
            return [dict(g) for g in w.gear]
        if line == "mem self":
            load = sum(k * w.weights.get(n.lower(), 0.0) for n, k in w.bag.items())
            return {"x": 1, "y": 1, "hp": 100, "maxhp": 100,
                    "sheet": {"maxload": w.maxload, "load": load, "age": 0}}
        if line == "mem map":
            return {"id": 1}
        if words[0] == "said":
            since = int(words[1])
            return {"now": w.market.ms, "said": [{"t": t, "text": s} for t, s in w.market.said if t > since]}
        if words[0] == "input":
            return {"ok": True, "open": w.market.input is not None}
        return {"ok": True}


def real_bot(w: World, **profile: Any) -> tuple[Bot, list[str]]:
    lines: list[str] = []

    def log(line: str, speak: bool = False) -> None:
        lines.append(line)

    p = dict(settings.PROFILE_DEFAULTS)
    p.update({"gem_keep_arnebia": 0, **profile})
    b = Bot(Link(w), p, log, threading.Event(), Clock())    # type: ignore[arg-type]
    b.agent_version = 86
    b.agent_sheet = True
    return b, lines
