"""The main window is built from mixins (gui/mainparts): two of them that define a method of the same name
leave only the first one in the class order, and the other one is never called (or is called with
arguments it doesn't take). Each name belongs to one part."""

from __future__ import annotations

from collections import defaultdict

import pytest

wx = pytest.importorskip("wx")


def test_no_two_parts_of_the_main_window_define_the_same_method() -> None:
    from unclefarmer.gui.main import MainFrame

    owners: dict[str, list[str]] = defaultdict(list)
    for cls in MainFrame.__mro__:
        if not cls.__module__.startswith("unclefarmer."):
            continue
        for name, value in vars(cls).items():
            if name.startswith("__") or not (callable(value) or isinstance(value, (property, staticmethod, classmethod))):
                continue
            owners[name].append(cls.__name__)
    twice = {name: classes for name, classes in owners.items() if len(classes) > 1}
    assert twice == {}, twice
