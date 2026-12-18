"""A team invite from a trusted player while a bot runs is accepted only when the Private messages
window's "Accept their team invites" is ticked (it is, by default), as it is when no bot runs."""

from __future__ import annotations

import pytest
from conftest import stand_in

from test_dialogs import DlgBot, invite_top
from unclefarmer import settings, trust
from unclefarmer.engine import team


def trusting() -> DlgBot:
    b = DlgBot(top=invite_top())
    b.trusted = trust.Trusted(["friend"])
    return b


def test_a_trusted_invite_is_declined_when_the_box_is_unticked() -> None:
    settings.update_app({"pm_accept_invites": False})
    b = trusting()
    assert b.clear_popups(force=True) is True
    assert b.closed == 1 and any("closed a window" in line for line in b.logs)
    assert not any("joined" in line for line in b.logs)


def test_a_trusted_invite_is_accepted_when_the_box_is_ticked() -> None:
    settings.update_app({"pm_accept_invites": True})
    b = trusting()
    assert b.clear_popups(force=True) is True
    assert any("joined Friend's team" in line for line in b.logs)


def test_a_trusted_invite_is_accepted_by_default() -> None:
    """Settings saved before the box existed hold no value: ticked, as the window shows it."""
    b = trusting()
    assert b.clear_popups(force=True) is True
    assert any("joined Friend's team" in line for line in b.logs)


def test_the_box_is_read_at_each_invite_not_once_for_the_run() -> None:
    b = trusting()
    settings.update_app({"pm_accept_invites": False})
    b.clear_popups(force=True)
    assert not any("joined" in line for line in b.logs)
    settings.update_app({"pm_accept_invites": True})
    b.open, b.top = True, invite_top()
    b.clear_popups(force=True)
    assert any("joined Friend's team" in line for line in b.logs)


def test_an_unticked_box_never_presses_accept(monkeypatch: pytest.MonkeyPatch) -> None:
    pressed: list[object] = []
    settings.update_app({"pm_accept_invites": False})
    b = trusting()
    monkeypatch.setattr(team, "accept_invite", stand_in(team.accept_invite, lambda bot: pressed.append(bot) or True))
    b.clear_popups(force=True)
    assert pressed == []
