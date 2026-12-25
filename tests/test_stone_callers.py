"""No stone is used behind the player's back.

The player's box "Use teleport stones and the hearthstone from the bag in routes and when stuck" is the one say over
a stone the bot would use on its own: in the routes it plans (travel.plan_for_profile) and as the last way out of
a stuck walk (WalkingMixin._stone_out). Both ask travel.stones_allowed. What the player asks for by name needs no
box: the end "Home, with the hearthstone", "To end on a map without monsters, go home with the hearthstone first", the flight at low HP, a script's
`hearthstone` and `use`, the `home` message.

This keeps every way a stone is pressed in the open. Three kinds of use are watched: .go_home(...) (also kept in a
name, `home = b.go_home`, or named as text); a .key(...) or .use_item(...) that presses the stone itself (in a function
that reads the profile's hearthstone key or item name, or that uses the item of a plan leg or of a script line); and
any other call handed the profile's hearthstone key or item itself (p["hearthstone_key"], p.get("hearthstone_item")),
except in the windows (gui/), which only show the profile's key and item in a box. Each decision carries a note on its line or within the lines just above it: "# stone: box" (it asks the stones box
first), "# stone: asked" (the player asked for it by name), "# stone: end-box" (its own box, "To end on a map without
monsters, go home with the hearthstone first"), "# stone: plan" (a leg of a plan that plan_for_profile made, which asked
the box) or "# stone: funnel" (go_home's own press: its callers carry the notes). A note answers for one decision: the
key and the item of one if/elif (the two ways of pressing the same stone) share one, and any other use - a second one
in the same branch, or in the next statement - needs a note of its own, so it is decided one way or the other. What is not
seen: a stone pressed through a call that is given the key or the item only by a variable of another function. And the
stones box is never read anywhere but in travel.stones_allowed, and no route planner is handed the bag except
plan_for_profile."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "unclefarmer"
NOTE = re.compile(r"#\s*stone:\s*(box|asked|end-box|plan|funnel)\b")
NOTE_LINES = 5                      # the note is on the call's line or within the lines above it that make this many
BOX_KEY = "use_travel_items"
# where the box's key may be written: its default and field, the window that shows it, and its one reader
BOX_FILES = {"settings.py", "travel.py", str(Path("gui") / "profile.py")}
PRESSES = {"key", "use_item"}       # what presses a stone in the game
STONE_KEYS = {"hearthstone_key", "hearthstone_item"}      # the profile's own words for the hearthstone
# calls that only read the profile's key or item, or say it: no press
READERS = {"get", "pop", "setdefault", "hotkey_of", "log", "say", "format", "lower", "strip"}
PLANNERS = {"plan", "_plan"}        # travel's route planners, which take the bag (the stones in it) as a keyword
STONE_ARGUMENTS = {"bag", "hearth_home", "hearth_key", "hearth_item", "items"}
NOTE_KINDS = "'# stone: box|asked|end-box|plan|funnel'"


def python_files() -> Iterator[Path]:
    yield from sorted(p for p in PACKAGE.rglob("*.py") if "__pycache__" not in p.parts)


def reads_the_hearthstone(function: ast.AST | None) -> bool:
    return function is not None and any(
        isinstance(n, ast.Constant) and n.value in STONE_KEYS for n in ast.walk(function))


def names_a_leg_item(call: ast.Call) -> bool:
    """Is the call's argument the "item" of something: use_item(leg["item"]), use_item(o["item"])?"""
    return any(isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "item"
               for arg in call.args for n in ast.walk(arg))


def holds_the_stone(node: ast.AST) -> bool:
    """Is this the profile's hearthstone key or item itself - p["hearthstone_key"], p.get("hearthstone_item") or
    "Hearthstone"? A call other than .get is not looked into: what it gives back is another matter."""
    if isinstance(node, ast.Subscript):
        return isinstance(node.slice, ast.Constant) and node.slice.value in STONE_KEYS
    if isinstance(node, ast.Call):
        func = node.func
        return (isinstance(func, ast.Attribute) and func.attr == "get" and bool(node.args)
                and isinstance(node.args[0], ast.Constant) and node.args[0].value in STONE_KEYS)
    return any(holds_the_stone(child) for child in ast.iter_child_nodes(node))


def presses_the_stone(call: ast.Call, inside: ast.AST | None, handed: bool = True) -> bool:
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == "go_home":
        return True
    if func.attr in PRESSES and (reads_the_hearthstone(inside) or (func.attr == "use_item" and names_a_leg_item(call))):
        return True
    given = [*call.args, *(k.value for k in call.keywords)]
    return handed and func.attr not in READERS and any(holds_the_stone(arg) for arg in given)


def parents_of(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def function_of(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> ast.AST | None:
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node
    return None


def decision_of(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> tuple[ast.AST | None, str]:
    """(the `if` that opens the if/elif this use is a test or a simple statement of, which of its branches) - or
    (None, "") for a use that stands on its own: in a loop, a `with`, a deeper block."""
    stmt = node
    while not isinstance(stmt, ast.stmt) and stmt in parents:
        stmt = parents[stmt]
    owner: ast.AST
    if isinstance(stmt, ast.If):
        owner, branch = stmt, "test"                            # (a body statement would have stopped below it)
    else:
        parent = parents.get(stmt)
        if not isinstance(parent, ast.If):
            return None, ""
        owner, branch = parent, "body" if stmt in parent.body else "else"
    root = owner
    above = parents.get(root)
    while isinstance(above, ast.If) and above.orelse == [root]:       # an elif: the chain goes on above
        root, above = above, parents.get(above)
    return root, "%d:%s" % (id(owner), branch)


def stone_uses(source: str, handed: bool = True) -> list[tuple[int, ast.AST | None, int]]:
    """(line, the function that holds it, the decision it belongs to) of every use of a stone, in the order of the
    source (see the module's note). Two uses of one decision are the two sides of an if/elif; a second use in the
    same branch is a decision of its own."""
    tree = ast.parse(source)
    parents = parents_of(tree)
    found: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if presses_the_stone(node, function_of(node, parents), handed):
                found.append(node)
        elif isinstance(node, ast.Attribute) and node.attr == "go_home":
            call = parents.get(node)
            if not (isinstance(call, ast.Call) and call.func is node):      # kept in a name, not called here
                found.append(node)
        elif isinstance(node, ast.Constant) and node.value == "go_home":     # named as text (getattr, a table)
            found.append(node)
    found.sort(key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)))
    taken: set[tuple[int, str]] = set()
    uses: list[tuple[int, ast.AST | None, int]] = []
    for node in found:
        root, branch = decision_of(node, parents)
        decision = id(node)
        if root is not None and (id(root), branch) not in taken:
            taken.add((id(root), branch))
            decision = id(root)
        uses.append((getattr(node, "lineno", 0), function_of(node, parents), decision))
    return uses


def stone_calls(source: str) -> list[tuple[int, ast.AST | None]]:
    """(line, the function that holds it) of every use of a stone."""
    return [(line, function) for line, function, _decision in stone_uses(source)]


def asks_the_box(function: ast.AST | None) -> bool:
    return function is not None and any(
        isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "stones_allowed"
        for n in ast.walk(function))


def unexplained(source: str, handed: bool = True) -> list[str]:
    """What is wrong with the uses of a stone in this source, one line each (none: all is as it should be)."""
    notes = [(n, m.group(1)) for n, text in enumerate(source.splitlines(), 1) for m in [NOTE.search(text)] if m]
    spent: set[int] = set()                  # the notes that answer for a decision already
    answered: dict[int, str] = {}            # decision -> its note's kind
    wrong: list[str] = []
    for line, function, decision in stone_uses(source, handed):
        if decision in answered:
            continue
        near = [(n, kind) for n, kind in notes if line - NOTE_LINES < n <= line and n not in spent]
        if not near:
            wrong.append("line %d: no %s note" % (line, NOTE_KINDS))
            answered[decision] = ""          # (said once for the decision, not again for its other side)
            continue
        n, kind = near[-1]                   # the nearest one above it
        spent.add(n)
        answered[decision] = kind
        if kind == "box" and not asks_the_box(function):
            wrong.append("line %d: noted 'box' but its function never asks travel.stones_allowed" % line)
    return wrong


def planners_given_stones(source: str) -> list[int]:
    """The lines of every call of a route planner (plan, _plan) handed the bag, or what the bag's stones need."""
    found: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if name in PLANNERS and any(k.arg in STONE_ARGUMENTS for k in node.keywords):
            found.append(node.lineno)
    return found


def test_every_use_of_a_stone_says_why_it_may_be_used() -> None:
    wrong = [f"{path.relative_to(PACKAGE)}: {why}" for path in python_files()
             for why in unexplained(path.read_text(encoding="utf-8"), handed="gui" not in path.relative_to(PACKAGE).parts)]
    assert not wrong, (
        "a stone is used here with no say of the player: " + "; ".join(wrong) + ". A use the bot makes on its "
        "own (a way out, a route, a fallback) must ask travel.stones_allowed(profile) first and be noted "
        "'# stone: box'; a use the player asked for by name is noted '# stone: asked' (or '# stone: end-box' for the "
        "box \"To end on a map without monsters, go home with the hearthstone first\")")


def test_the_stones_box_is_read_in_one_place() -> None:
    readers = [str(path.relative_to(PACKAGE)) for path in python_files()
               if path.relative_to(PACKAGE).as_posix() not in {Path(f).as_posix() for f in BOX_FILES}
               and re.search(r"['\"]%s['\"]" % BOX_KEY, path.read_text(encoding="utf-8"))]
    assert not readers, (
        "the stones box (%s) is read in %s: read it through travel.stones_allowed(profile), so that every use of a "
        "stone on the bot's own follows one rule" % (BOX_KEY, ", ".join(readers)))


def test_no_route_planner_is_handed_the_bag_but_by_the_profiles_planner() -> None:
    """The stones in a route come from the bag the planner is given: only travel.plan_for_profile (which asks the
    box) gives it one. The other callers of plan only cost a route and leave the stones out."""
    wrong = [f"{path.relative_to(PACKAGE)}:{line}" for path in python_files() if path.name != "travel.py" or path.parent != PACKAGE
             for line in planners_given_stones(path.read_text(encoding="utf-8"))]
    assert not wrong, "a route planner is handed the bag here: " + ", ".join(wrong) + " (use travel.plan_for_profile)"


# ---------------------------------------------------------------- the check itself
TAGGED = '''
class Bot:
    def a(self):
        # stone: asked - a script says it
        self.go_home()

    def b(self):
        if not travel.stones_allowed(self.p):
            return False
        # stone: box - asked just above
        return self.go_home(tries=1)

    def c(self, leg):
        # stone: plan - a leg of a plan
        if self.p.get("hearthstone_key"):
            self.key(self.p["hearthstone_key"])
        elif not self.use_item(leg["item"]):
            return False
'''


def test_a_noted_use_passes() -> None:
    assert unexplained(TAGGED) == []


def test_a_use_with_no_note_is_found() -> None:
    assert unexplained("def f(b):\n    b.go_home()\n") == ["line 2: no %s note" % NOTE_KINDS]


def test_a_note_too_far_above_does_not_count() -> None:
    source = "def f(b):\n    # stone: asked\n" + "    x = 1\n" * NOTE_LINES + "    b.go_home()\n"
    assert len(unexplained(source)) == 1
    near = "def f(b):\n    # stone: asked\n" + "    x = 1\n" * (NOTE_LINES - 2) + "    b.go_home()\n"
    assert unexplained(near) == []                      # (the note, what is between and the call make the five lines)


def test_a_box_note_without_the_question_is_found() -> None:
    source = "def f(b):\n    # stone: box\n    b.go_home()\n"
    assert unexplained(source) == ["line 3: noted 'box' but its function never asks travel.stones_allowed"]


# a note answers for one decision, not for everything below it
@pytest.mark.parametrize("source, lines", [
    ("def f(b):\n    # stone: asked\n    b.go_home()\n    b.go_home()\n", [4]),                          # the next statement
    ("def f(b):\n    # stone: asked\n    b.go_home()\n    if b.x:\n        b.go_home()\n", [5]),       # one in an `if` after it
    ("def f(b):\n    # stone: asked\n    b.go_home(); b.go_home()\n", [3]),                            # two on a line
    ("def f(b):\n    # stone: asked\n    if b.x:\n        b.go_home()\n        b.go_home()\n", [5]),    # the same branch twice
    ("def f(b):\n    # stone: asked\n    for _ in range(2):\n        b.go_home()\n    b.go_home()\n", [5]),
], ids=["next statement", "an if after it", "one line", "same branch", "after a loop"])
def test_a_note_answers_for_one_decision_only(source: str, lines: list[int]) -> None:
    assert unexplained(source) == ["line %d: no %s note" % (n, NOTE_KINDS) for n in lines]


def test_the_two_ways_of_one_press_share_a_note_and_each_other_use_has_its_own() -> None:
    both = ("def f(b, key, item):\n    # stone: funnel\n    if key:\n        b.log('x')\n        b.key(key)\n"
            "    elif not b.use_item(item):\n        return False\n    b.p.get('hearthstone_item')\n")
    assert unexplained(both) == []
    other = both + "    b.go_home()\n"
    assert unexplained(other) == ["line 9: no %s note" % NOTE_KINDS]
    twice = both + "    # stone: asked\n    b.go_home()\n"
    assert unexplained(twice) == []


def test_a_note_cannot_answer_for_the_use_above_it() -> None:
    assert unexplained("def f(b):\n    b.go_home()\n    # stone: asked\n") == ["line 2: no %s note" % NOTE_KINDS]


@pytest.mark.parametrize("source", [
    "def f(b):\n    if b.p.get('hearthstone_key'):\n        b.key(b.p['hearthstone_key'])\n",       # the key pressed
    "def f(b):\n    n = b.p['hearthstone_item']\n    b.use_item(n)\n",                              # the item by name
    "def f(b, leg):\n    b.use_item(leg['item'])\n",                                               # a plan leg's item
    "def f(b, node):\n    b.use_item(node.opts['item'])\n",                                        # a script line's item
    "def f(b):\n    home = b.go_home\n    home()\n",                                                # kept in a name
    "def f(b):\n    getattr(b, 'go_home')()\n",                                                     # named as text
    "def f(b):\n    b.press_item(b.p['hearthstone_item'])\n",                                       # another call name
    "def f(b):\n    b.tap(b.p.get('hearthstone_key') or 'F5')\n",
    "def f(b):\n    b.press(key=b.p['hearthstone_key'])\n",
], ids=["key", "item name", "leg item", "script item", "alias", "text", "other name", "get", "keyword"])
def test_a_press_of_a_stone_with_no_note_is_found(source: str) -> None:
    assert len(unexplained(source)) == 1


@pytest.mark.parametrize("source", [
    "def go_home(self):\n    pass\n", "x = go_home\n", "def f(b):\n    b.hearth()\n",
    "def f(b):\n    b.use_item('Large Red Potion')\n",                         # a potion: no stone
    "def f(b, name):\n    b.use_item(name)\n",                                # (no word of a stone in this function)
    "def f(b):\n    b.key('F5')\n",                                           # any key
    "def f(b):\n    return b.p.get('hearthstone_item')\n",                    # reads the name, presses nothing
    "def f(b):\n    return b.hotkey_of(b.p.get('hearthstone_item') or 'Hearthstone')\n",      # looks a hotkey up
    "def f(b):\n    b.log(b.p['hearthstone_key'])\n",                         # says it
    "def f(b):\n    b.show(str(b.p['hearthstone_key']))\n",                   # (what a call gives back is not looked into)
    "def f(b):\n    'go_home is what it does'\n",                             # a sentence
])
def test_what_is_no_press_of_a_stone_is_left_alone(source: str) -> None:
    assert unexplained(source) == []


def test_a_window_that_shows_the_key_in_a_box_presses_nothing() -> None:
    window = "def page(f, p):\n    f.text('Hearthstone item:', p['hearthstone_item'])\n"
    assert unexplained(window) != []                                   # (anywhere else that would be a use)
    assert unexplained(window, handed=False) == []
    assert unexplained("def page(f):\n    f.go_home()\n", handed=False) != []      # but a press is a press


def test_a_planner_handed_the_bag_is_found() -> None:
    assert planners_given_stones("def f():\n    travel.plan(1, (0, 0), 2, bag=rows)\n") == [2]
    assert planners_given_stones("def f():\n    plan(1, (0, 0), 2, hearth_home='1,2,3')\n") == [2]


def test_a_planner_that_only_costs_a_route_is_left_alone() -> None:
    assert planners_given_stones("def f():\n    travel.plan(1, (0, 0), 2, (3, 3), with_cost=True)\n") == []
    assert planners_given_stones("def f():\n    travel.plan_for_profile(p, 1, (0, 0), 2, bag=rows)\n") == []


def test_the_scan_sees_the_presses_it_is_there_for() -> None:
    """The guard must not go blind: go_home and teleport press the stone twice each (the key, the bag), and the
    script has its `hearthstone` and `use` lines."""
    found = {name: [line for line, _fn in stone_calls((PACKAGE / name).read_text(encoding="utf-8"))]
             for name in ("engine/botparts/travel.py", "engine/script.py", "engine/botparts/walking.py")}
    assert len(found["engine/botparts/travel.py"]) >= 4
    assert len(found["engine/script.py"]) >= 2
    assert len(found["engine/botparts/walking.py"]) >= 1


def test_the_files_that_may_name_the_box_exist() -> None:
    for name in BOX_FILES:
        assert (PACKAGE / name).is_file(), name
