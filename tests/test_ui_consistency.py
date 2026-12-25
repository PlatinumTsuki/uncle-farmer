# pyright: reportPrivateUsage=false
"""Consistent UI margins, spacing scale, and keyboard tab order across dialogs and frames."""

from __future__ import annotations

import datetime as dt
import os
import re
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import ROOT, returning

wx = pytest.importorskip("wx")

from unclefarmer.gui import (  # noqa: E402
    autopilot, bagmanager, carryon, chain, changelog, chat, chat_filters, common,
    contact, copyfrom, disabled, gathering, keyboard, messages, results, schedules, scripts,
    setup, silencer, triggers, walk,
)


@pytest.fixture(scope="module")
def frame() -> Iterator[Any]:
    app = wx.App.Get() or wx.App(False)
    try:
        top = wx.Frame(None)
    except Exception as e:                      # no desktop to make windows on
        pytest.skip("no windows here: %s" % e)
    yield top
    top.Destroy()
    del app


def _sizer_windows(sizer: Any) -> list[Any]:
    out: list[Any] = []
    for item in sizer.GetChildren():
        if item.IsWindow():
            window = item.GetWindow()
            if window and window.IsShown() and window.AcceptsFocusFromKeyboard():
                out.append(window)
        elif item.IsSizer():
            out.extend(_sizer_windows(item.GetSizer()))
    return out


def _reversed_tab_pairs(dialog: Any) -> list[tuple[str, str]]:
    sizer = dialog.GetSizer()
    if sizer is None:
        return []
    visible = _sizer_windows(sizer)
    reversed_pairs: list[tuple[str, str]] = []
    for first, second in zip(visible, visible[1:]):
        parent = first.GetParent()
        if parent is second.GetParent():
            children = list(parent.GetChildren())
            if children.index(first) > children.index(second):
                reversed_pairs.append((first.GetLabel() or type(first).__name__,
                                       second.GetLabel() or type(second).__name__))
    return reversed_pairs


def test_gui_modules_have_no_raw_tabs_trailing_spaces_or_off_scale_borders() -> None:
    gui_dir = os.path.join(ROOT, "unclefarmer", "gui")
    allowed = {common.LABEL_GAP, common.CONTROL_GAP, common.SECTION_GAP, common.MARGIN}
    pattern = re.compile(r"wx\.(?:ALL|TOP|BOTTOM|LEFT|RIGHT)[^,]*,\s*(\d+)|AddSpacer\((\d+)\)")
    off_scale: list[tuple[str, int, int]] = []
    raw_tabs: list[str] = []
    trailing: list[tuple[str, int]] = []
    for dirpath, _dirnames, filenames in os.walk(gui_dir):
        for name in sorted(filenames):
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            if "\t" in text:
                raw_tabs.append(rel)
            for lineno, line in enumerate(text.splitlines(), 1):
                if line.rstrip(" ") != line:
                    trailing.append((rel, lineno))
                for border, spacer in pattern.findall(line):
                    val = int(border or spacer)
                    if val not in allowed:
                        off_scale.append((rel, lineno, val))
    assert raw_tabs == []
    assert trailing == []
    assert off_scale == []


def _dialogs(top: Any) -> list[common.Dialog]:
    return [
        autopilot.AutopilotDialog(top, "Hero", [], None),
        bagmanager.BagManagerDialog(top, "Hero"),
        carryon.CarryOnDialog(top, ["Hero: Wolf Prairie"], 5),
        chain.ChainDialog(top, ["Hero"], ["Plan 1"]),
        changelog.ChangelogDialog(top, None),
        chat.ChatSettings(top, {}),
        chat_filters.FilterEditor(top, None),
        chat_filters.FilterManager(top, [], returning(None), lambda _line: "", returning(True)),
        contact.ContactDialog(top),
        copyfrom.CopyFromDialog(top, ["A", "B"], [("combat", "Combat")]),
        disabled.DisabledDialog(top, None, dt.datetime.now),
        common.KeyDialog(top, "Attack", "1"),
        gathering.GatheringDialog(top, "Hero", returning(None)),
        keyboard.KeyboardDialog(top, "Hero", 42),
        messages.MessagesDialog(top, {}),
        results.ResultsDialog(top, "Hero", returning(None)),
        scripts.ScriptDialog(top, ""),
        setup.SetupDialog(top, {}),
        silencer.SilencerDialog(top, 42, "Hero", lambda: None, start_discovery=False),
        triggers.StepEditor(top, None),
        walk.WalkDialog(top, returning(None)),
    ]


def test_dialogs_share_consistent_margins_and_tab_order(frame: Any) -> None:
    for dialog in _dialogs(frame):
        with dialog:
            assert isinstance(dialog, common.Dialog)
            sizer = dialog.GetSizer()
            assert sizer is not None
            children = list(sizer.GetChildren())
            name = type(dialog).__name__
            assert children, name
            assert all(item.GetBorder() == common.MARGIN for item in children if item.GetBorder()), name
            assert _reversed_tab_pairs(dialog) == [], name


def test_schedules_dialog_uses_consistent_outer_margins_and_no_double_footer_gap(frame: Any) -> None:
    from unittest.mock import MagicMock

    sch = MagicMock()
    sch.for_kind.return_value = []
    with schedules.SchedulesDialog(frame, sch, [], str, [], dt.datetime.now) as dialog:
        sizer = dialog.GetSizer()
        assert sizer is not None
        items = list(sizer.GetChildren())
        assert [item.GetBorder() for item in items] == [common.MARGIN, common.MARGIN]
        assert not (items[0].GetFlag() & wx.BOTTOM)
        assert _reversed_tab_pairs(dialog) == []
