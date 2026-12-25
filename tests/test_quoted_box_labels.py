# pyright: reportPrivateUsage=false
# White-box test: it calls the walk's own _stone_out (a leading-underscore name) on a stand-in.
"""The notes that quote a tick box by its label (the stone stop, "kept in the bag", the route's "Not used",
the selling page) quote it without its Alt letter, whichever way a translation writes that letter: the "&"
before it, or the "(&X)" some languages put at the end of the label (Turkish, Spanish)."""

from __future__ import annotations

import gettext
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest

from unclefarmer import i18n, travel
from unclefarmer.engine import town
from unclefarmer.engine.botparts.walking import WalkingMixin

ONLY_RUN = "Items with no rule: touch &only what this run picked up"


class Marked(gettext.NullTranslations):
    """A catalog that writes the Alt letter at the end of a label, as "Ekle (&A)" does."""

    TABLE = {travel.STONES_BOX: "Tasi kullan (&T)", ONLY_RUN: "Yalniz bunu al (&O)"}

    def gettext(self, message: str) -> str:
        return self.TABLE.get(message, message)


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "_translation", Marked())


def logging_to(lines: list[str]) -> Callable[..., None]:
    def log(line: str, speak: bool = False) -> None:
        lines.append(line)
    return log


def test_the_stone_stop_quotes_the_box_without_its_letter(marked: None) -> None:
    said: list[str] = []
    stuck = SimpleNamespace(p={"use_travel_items": False}, has_hearthstone=lambda: True, _stone_withheld="",
                            log=logging_to(said))
    assert WalkingMixin._stone_out(cast(Any, stuck), "12,5") is False
    assert said == ['stuck near 12,5; the hearthstone was not used because "Tasi kullan" is unticked']
    assert stuck._stone_withheld == said[0]


def test_the_kept_in_bag_advice_quotes_the_box_without_its_letter(marked: None) -> None:
    lines: list[str] = []
    bot = SimpleNamespace(log=logging_to(lines))
    town.kept_in_bag(cast(Any, bot), [("Milkfish", 40)])
    assert 'or untick "Yalniz bunu al"' in lines[1] and "(" not in lines[1].split("untick")[1]


def test_the_route_note_quotes_the_box_without_its_letter(marked: None) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import walk
    assert walk.box_name(travel.STONES_BOX) == "Tasi kullan"
    assert walk.box_name("Use &airships") == "Use airships"


def test_the_selling_page_quotes_the_box_without_its_letter(marked: None) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui.gathering import GatheringDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = GatheringDialog(frame, "Hero", lambda: None)
    try:
        texts: list[str] = []

        def collect(window: Any) -> None:
            for child in window.GetChildren():
                if isinstance(child, wx.StaticText):
                    texts.append(child.GetLabel())
                collect(child)
        collect(dlg)
        note = next(t for t in texts if t.startswith("Everything the buyer lists is sold"))
        assert '"Yalniz bunu al"' in note and "(&" not in note
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()
