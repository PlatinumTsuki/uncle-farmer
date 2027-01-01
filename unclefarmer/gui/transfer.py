"""Tools, Arnebia transfer: who pays, who receives, the piece and how far it is enhanced, and what the
transfer is at (engine/transfer.py does the work, gui/mainparts/transfer.py the lap after lap)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import wx

from .. import settings
from ..engine import transfer
from ..i18n import N_, _
from .common import Dialog, Form, ask, error, info, labeled, ok_cancel

# Where the payer's Forger and Gem Craftsman, and the main character's Gem Craftsman, are
PLACES = (("city", N_("The nearest city's")), ("gang", N_("Its own gang's (cheaper)")), ("other", N_("Another gang's, by name")))
KINDS = (N_("Weapon"), N_("Equipment"))      # the crystals a piece takes, as transfer.Gear.kind names them


def place_of(value: str) -> tuple[int, str]:
    """(the choice's index, the gang's name) of a setting: city, gang, gang:<name>."""
    if value.startswith("gang:") and value[5:].strip():
        return 2, value[5:].strip()
    return (1, "") if value == "gang" else (0, "")


def place_value(index: int, name: str) -> str:
    if index == 2 and name.strip():
        return "gang:" + name.strip()
    return "gang" if index == 1 else "city"


def money(n: int) -> str:
    return "{:,}".format(n)


def account_of(key: str) -> str:
    email: object = settings.load_profile(key).get("login_email")
    return email.strip().lower() if isinstance(email, str) else ""


def state_text(st: transfer.State) -> str:
    """What the transfer is at, in a few lines a screen reader reads at once."""
    lines: list[str] = []
    if st.bought or st.stored or st.taken or st.crystals or st.shards:
        lines.append(_("In hand: {bought} pieces with the payer, {stored} in the Soul Storehouse, {taken} with the "
                       "main character, {crystals} crystals and {shards} shards still to sell.",
                       bought=len(st.bought), stored=len(st.stored), taken=len(st.taken),
                       crystals=sum(st.crystals.values()), shards=sum(st.shards.values())))
    else:
        lines.append(_("Nothing in hand."))
    if st.spent or st.received:
        share = round(100 * st.received / st.spent) if st.spent else 0
        lines.append(_("So far: the payer spent {spent}, the main character received {received} ({share}%), {n} "
                       "pieces in {laps} laps.", spent=money(st.spent), received=money(st.received), share=share,
                       n=st.pieces, laps=st.laps))
    if st.note:
        lines.append(_("Last: {note}", note=st.note))
    return "\n".join(lines)


class TransferDialog(Dialog):
    """The transfer's settings. Save keeps them; Start saves and starts it (ID_YES)."""

    def __init__(self, parent: wx.Window, characters: Sequence[str], busy: bool = False) -> None:
        super().__init__(parent, title=_("Arnebia transfer"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.characters = list(characters)
        self.cfg: dict[str, Any] = transfer.load_settings()
        self.pieces: list[transfer.Gear] = []
        root = wx.BoxSizer(wx.VERTICAL)
        panel = wx.Panel(self)
        box = wx.BoxSizer(wx.VERTICAL)
        note = wx.StaticText(panel, label=_(
            "Moves arnebia from a character made for paying to your main character of the same account, at a loss: "
            "the payer buys pieces of equipment from the Weapon or Armor Merchant, enhances them at the Forger and "
            "puts them in the Soul Storehouse of Giant Rock City; the main character takes them out, breaks them "
            "down at the Blacksmith, breaks the crystals into shards and sells them. One character after the "
            "other in the game selected when it starts, lap after lap, until the payer can't pay for another "
            "piece. Nothing of yours is touched: only the pieces, crystals and shards of the transfer. Stop stops "
            "it; Start carries on where it was."))
        note.Wrap(600)
        box.Add(note, 0, wx.BOTTOM, 8)
        f = Form(panel)
        names = [settings.profile_display(c) for c in self.characters]
        self.payer = f.choice(_("The &payer (its arnebia goes):"), names, self._index(self.cfg["payer"]))
        self.receiver = f.choice(_("The &main character (receives it):"), names, self._index(self.cfg["receiver"]))
        self.piece = f.choice(_("The p&iece to enhance:"), [])
        self.target = f.number(_("&Enhance each piece to (+1 to +5):"), self.cfg["target"], 1, transfer.TARGET_MOST)
        self.per_lap = f.number(_("Pieces &bought in a lap, at most:"), self.cfg["per_lap"], 1, transfer.PER_LAP_MOST)
        self.reserve = f.number(_("Arnebia the payer always &keeps:"), self.cfg["reserve"], 0, 2_000_000_000)
        i, gang = place_of(str(self.cfg["payer_where"]))
        self.payer_where = f.choice(_("The payer's &Forger and Gem Craftsman:"), [_(n) for _k, n in PLACES], i)
        self.payer_gang = f.text(_("The payer's other &gang, by name:"), gang)
        i, gang = place_of(str(self.cfg["receiver_where"]))
        self.receiver_where = f.choice(_("The main character's Gem C&raftsman:"), [_(n) for _k, n in PLACES], i)
        self.receiver_gang = f.text(_("The main character's ot&her gang, by name:"), gang)
        self.each = f.readonly(_("Each piece, &on average:"), "", lines=2)
        box.Add(f.grid, 0, wx.EXPAND)
        self.status = labeled(panel, box, _("Where the transfer i&s:"),
                              lambda w: wx.TextCtrl(w, style=wx.TE_READONLY | wx.TE_MULTILINE, size=wx.Size(-1, 90)))
        panel.SetSizer(box)
        root.Add(panel, 1, wx.EXPAND | wx.ALL, 12)
        ok_cancel(self, root, _("Sa&ve"), extra=[(_("S&tart the transfer"), self.on_start),
                                                (_("Start the totals &again"), self.on_again)])
        if busy:
            # the half going would write its own totals back over the fresh ones
            for child in self.GetChildren():
                if isinstance(child, wx.Button) and child.GetLabel() in (_("Start the totals &again"),
                                                                         _("S&tart the transfer")):
                    child.Disable()
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(620, 560))
        for c in (self.payer, self.receiver):
            c.Bind(wx.EVT_CHOICE, lambda e: self.refresh())
        self.piece.Bind(wx.EVT_CHOICE, lambda e: self.show_estimate())
        self.target.Bind(wx.EVT_SPINCTRL, lambda e: self.show_estimate())
        for c in (self.payer_where, self.receiver_where):
            c.Bind(wx.EVT_CHOICE, lambda e: self.sync_gangs())
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.fill_pieces(int(self.cfg["gear"]))
        self.sync_gangs()
        self.show_state()

    def _index(self, key: str) -> int:
        return next((i for i, c in enumerate(self.characters) if key and settings.same_character(c, key)), 0)

    def _who(self, choice: wx.Choice) -> str:
        i = choice.GetSelection()
        return self.characters[i] if 0 <= i < len(self.characters) else ""

    # ---------------------------------------------------------------- what the window shows
    def fill_pieces(self, keep: int) -> None:
        """The payer's pieces: the best for it first, then each it can use (its class and level from its
        last scan; every piece when the scan says nothing)."""
        payer = self._who(self.payer)
        cls, level = transfer.payer_info(settings.load_profile(payer)) if payer else (None, None)
        self.pieces = transfer.choices(cls, level)
        best = transfer.best(cls, level)
        labels = [_("The best weapon for the payer ({name})", name=best.name) if best else
                  _("The best weapon for the payer (scan it first: Character, Scan now)")]
        labels += [self.piece_label(g) for g in self.pieces]
        self.piece.Set(labels)
        at = next((i + 1 for i, g in enumerate(self.pieces) if g.type == keep), 0)
        self.piece.SetSelection(at)
        self.show_estimate()

    @staticmethod
    def piece_label(g: transfer.Gear) -> str:
        return _("{name}, level {level}, {price} arnebia ({kind} crystals of level {lv})", name=g.name,
                 level=g.level, price=money(g.price), kind=_(g.kind), lv=g.crystal_level)

    def chosen(self) -> transfer.Gear | None:
        i = self.piece.GetSelection()
        if i >= 1 and i - 1 < len(self.pieces):
            return self.pieces[i - 1]
        payer = self._who(self.payer)
        cls, level = transfer.payer_info(settings.load_profile(payer)) if payer else (None, None)
        return transfer.best(cls, level)

    def show_estimate(self) -> None:
        g = self.chosen()
        if g is None:
            self.each.SetValue(_("No piece the payer can use is known yet."))
            return
        st = transfer.load_state(transfer.pair_key(self._who(self.payer), self._who(self.receiver)))
        spent, got = transfer.estimate(g, self.target.GetValue(), st.learned)
        share = round(100 * got / spent) if spent else 0
        self.each.SetValue(_("{name}: the payer spends about {spent}, about {got} reaches the main character "
                             "({share}%).", name=g.name, spent=money(spent), got=money(got), share=share))

    def show_state(self) -> None:
        pair = transfer.pair_key(self._who(self.payer), self._who(self.receiver))
        self.status.SetValue(state_text(transfer.load_state(pair)))

    def refresh(self) -> None:
        """Another payer or main character: its pieces (the one chosen kept when it can use it too)."""
        i = self.piece.GetSelection()
        keep = self.pieces[i - 1].type if 1 <= i <= len(self.pieces) else int(self.cfg["gear"])
        self.fill_pieces(keep)
        self.show_state()

    def sync_gangs(self) -> None:
        self.payer_gang.Enable(self.payer_where.GetSelection() == 2)
        self.receiver_gang.Enable(self.receiver_where.GetSelection() == 2)

    # ---------------------------------------------------------------- saving
    def problem(self) -> tuple[str, wx.Window] | None:
        """Why these settings can't run, and the box to fix it in; None when they can."""
        payer, receiver = self._who(self.payer), self._who(self.receiver)
        if not self.characters:
            return _("No character can be logged in by the bot yet: log in to each one once by hand, so its account "
                     "is known."), self.payer
        if not payer or not receiver:
            return _("Choose the payer and the main character."), self.payer
        if settings.same_character(payer, receiver):
            return _("The payer and the main character must be two characters."), self.receiver
        if account_of(payer) != account_of(receiver):
            return _("The two characters must be on the same account: the Soul Storehouse is shared by an "
                     "account's characters only."), self.receiver
        apart = transfer.two_servers(payer, receiver)
        if apart:
            return apart, self.receiver
        if self.chosen() is None:
            return _("Choose the piece to enhance (or scan the payer first: Character, Scan now)."), self.piece
        for where, gang in ((self.payer_where, self.payer_gang), (self.receiver_where, self.receiver_gang)):
            if where.GetSelection() == 2 and not gang.GetValue().strip():
                return _("Type the gang's name, or choose another place."), gang
        return None

    def save(self) -> bool:
        wrong = self.problem()
        if wrong is not None:
            error(self, wrong[0])
            wrong[1].SetFocus()
            return False
        i = self.piece.GetSelection()
        self.cfg.update(payer=self._who(self.payer), receiver=self._who(self.receiver),
                        gear=self.pieces[i - 1].type if 1 <= i <= len(self.pieces) else 0,
                        target=self.target.GetValue(), per_lap=self.per_lap.GetValue(), reserve=self.reserve.GetValue(),
                        payer_where=place_value(self.payer_where.GetSelection(), self.payer_gang.GetValue()),
                        receiver_where=place_value(self.receiver_where.GetSelection(), self.receiver_gang.GetValue()))
        try:
            transfer.save_settings(self.cfg)
        except OSError as e:
            error(self, _("The settings couldn't be saved: {err}", err=e))
            return False
        return True

    def on_ok(self, _evt: wx.CommandEvent) -> None:
        if self.save():
            self.EndModal(wx.ID_OK)

    def on_start(self, _evt: object = None) -> None:
        if self.save():
            self.EndModal(wx.ID_YES)

    def on_again(self, _evt: object = None) -> None:
        pair = transfer.pair_key(self._who(self.payer), self._who(self.receiver))
        if not ask(self, _("Start the totals again? What is in hand (pieces, crystals, shards) is kept and handed "
                           "over as before.")):
            return
        try:
            transfer.fresh_start(pair)
        except OSError as e:
            error(self, _("The settings couldn't be saved: {err}", err=e))
            return
        self.show_state()
        info(self, _("The totals start again."))
