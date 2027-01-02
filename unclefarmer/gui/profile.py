"""Character settings: the choices a player makes for one character, and the advanced ones.

The scan fills in keys, skills, potions, beasts and pets from the game, so the main window asks
only for real decisions (how to fight, which potion, which beast, which pets). Keys and timings
live behind Advanced, for the rare player who needs them.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any, TypedDict, cast

import wx

from .. import gamekeys, scan, settings, speech, travel
from ..engine import bosses, combat, corpses, keyboard, medals, potions, profilecopy, triggers, xpcard, zonefarm
from ..i18n import N_, _
from ..link import AgentError, AgentLink, games
from .common import (CONTROL_GAP, Dialog, Form, Handler, KeyDialog, ask, buttons, enable_label, error, first_selected, group, info,
                     key_ok, labeled, ok_cancel, opens, page, pick, read_decimal, save_file, select_row, show_control, tabs)
from .copyfrom import CopyFromDialog, other_characters
from .listgestures import Act, ListGestures
from .teamtab import load_team, save_team, team_page
from .triggers import SequenceEditor

STYLES = ("auto", "follow", "stationary")
REPAIR_WITH = ("toolbox_smith", "toolbox", "off")      # the "Repair gear" choice, in its list's order
# The fighting choices of the character window's own page, put back to their defaults by Advanced
# settings' "Reset the fighting settings" (with its own pages' fine tuning and the skills' uses).
MAIN_FIGHTING = ("attack_style", "fight_back", "nearest_monster", "fight_locked", "shoot_while_walking",
                 "skills_by_slot", "use_buffs", "use_dispel", "use_combos", "fill_empty_keys", "skill_page_one")
# What the character window's "Copy from another character" can copy, in its list's order.
COPY_PARTS = (("before", N_("Before farming list")), ("after", N_("After farming list")),
              ("fighting", N_("Attack settings and skill use (not the keys, PK mode, deaths, low HP, corpses, bosses "
                              "or chests)")),
              ("team", N_("Team settings (not Team Monster Hunting)")))
PK_MODE_LABELS = (N_("Pacifist mode"), N_("Pacifist mode with counterattack"), N_("Moral Mode"),
                  N_("Gang mode"), N_("Team mode"), N_("All mode"))
TARGET_MODE_LABELS = (N_("All"), N_("Own side"), N_("Enemies"), N_("NPCs"))

# A skill's choices in Advanced settings, in combat.SKILL_USES order.
USE_LABELS = (N_("The bot decides"), N_("Never"), N_("Only when HP is low"), N_("Whenever it's ready"))

# What each skill role in data/skills.json is, in the player's words.
ROLE_WORDS = {
    "base_attack": N_("basic attack"), "single_target": N_("attack"), "finisher": N_("finishing attack"),
    "lifesteal": N_("attack that heals you"), "aoe": N_("area attack"), "dot": N_("damage over time"),
    "debuff": N_("weakens the enemy"), "control": N_("stun or slow"), "heal": N_("heal"), "party_buff": N_("buff"),
    "self_buff": N_("buff"), "dispel": N_("removes debuffs"), "defensive": N_("shield"), "mobility": N_("movement"),
    "taunt": N_("taunt"), "anti_heal": N_("stops healing"), "teleport": N_("teleport"), "resurrect": N_("revive"),
    "engage": N_("charge in"), "reactive": N_("after a dodge or block"),
}

# (setting, label) for every key the bot presses; the scan or "Read keys from the game" fills them.
KEYS = (
    ("move.up", N_("Walk north")), ("move.down", N_("Walk south")), ("move.left", N_("Walk west")),
    ("move.right", N_("Walk east")),
    ("target.west", N_("Target west")), ("target.north", N_("Target north")), ("target.south", N_("Target south")),
    ("target.east", N_("Target east")),
    ("sheet_key", N_("Character sheet")), ("vitals_key", N_("Own HP")), ("points_key", N_("Accumulation points")),
    ("pet_vitals_key", N_("Pet HP")),
    ("pk_key", N_("Change PK mode")), ("target_mode_key", N_("Change target mode")),
    ("bag_up", N_("Previous item")), ("bag_down", N_("Next item")), ("bag_left", N_("Previous panel")),
    ("bag_right", N_("Next panel")), ("use_key", N_("Use item")), ("category_key", N_("Next category")),
    ("hearthstone_key", N_("Hearthstone hotkey")),
    ("discard_key", N_("Discard item")), ("enter_key", N_("Choose in a dialog")), ("esc_key", N_("Close a dialog")),
    ("action_menu_key", N_("Action menu")), ("teleport_key", N_("Teleport to the team leader")),
)
REQUIRED = {"move.up", "move.down", "move.left", "move.right", "target.west", "target.north", "target.south",
            "target.east", "pk_key", "target_mode_key", "bag_up", "bag_down", "bag_left", "bag_right",
            "use_key", "category_key"}
# The bot presses these without checking that they are set, and a value saved empty replaces the default:
# it would send a key line with no key and stop. So Change key never offers "none" for them.
ALWAYS_PRESSED = set(settings.ALWAYS_PRESSED_KEYS)


class PotionTiming(TypedDict):
    """potion_timing's fields: when to drink and how often, each "auto" unless ticked."""
    below_on: wx.CheckBox
    below: wx.SpinCtrl
    gap_on: wx.CheckBox
    gap: wx.TextCtrl


class PetCare(TypedDict):
    """pet_care's fields."""
    pet_heal: wx.CheckBox
    pet_heal_below: wx.SpinCtrl
    potions: dict[str, PotionTiming]
    food_on: wx.CheckBox
    food_below: wx.SpinCtrl


class PotionPick(TypedDict):
    """The character window's potion choice: its control, the plan line, and the choice's values."""
    choice: wx.Choice
    about: wx.TextCtrl
    values: list[str]


def get_key(p: dict[str, Any], k: str) -> str:
    if k.startswith("move."):
        return p["move_keys"].get(k[5:], "")
    if k.startswith("target."):
        return p["target_keys"].get(k[7:], "")
    return p.get(k, "") or ""


def key_setting(k: str) -> str:
    """The profile setting that holds KEYS' entry k: one dict for the four walking keys, one for the four
    targeting keys, else the entry's own name."""
    return "move_keys" if k.startswith("move.") else "target_keys" if k.startswith("target.") else k


def set_key(p: dict[str, Any], k: str, v: str) -> None:
    if k.startswith("move."):
        p["move_keys"][k[5:]] = v
    elif k.startswith("target."):
        p["target_keys"][k[7:]] = v
    else:
        p[k] = v


# The two boxes of potion_timing, "when" and "time", for a life potion and for a mana potion (the pet's follow
# theirs). A page holds both kinds, one after the other, and the two boxes read the same, so each kind has its
# own Alt letter: the same words, a different letter.
POTION_BOXES = {
    "hp": (N_("Set when to drink &myself"), N_("Set the time &between potions myself")),
    "mp": (N_("Set &when to drink myself"), N_("Set the time between &potions myself")),
}


def potion_timing(f: Form, p: dict[str, Any], kind: str) -> PotionTiming:
    """When to drink a kind of potion ("hp", "mp", "pet_hp", "pet_mp") and how often, each "auto"
    unless set by hand: {"below_on", "below", "gap_on", "gap"} for save_potion_timing."""
    below, gap = p.get(kind + "_below", "auto"), p.get(kind + "_cooldown", "auto")
    auto_below, auto_gap = below in (None, "", "auto"), gap in (None, "", "auto")
    when_box, time_box = POTION_BOXES[kind.removeprefix("pet_")]
    below_on, below_ctrl = f.optional(
        _(when_box), not auto_below, _("Drink below (%):"), 80 if auto_below else below, 1, 99)
    gap_on, gap_ctrl = f.optional(
        _(time_box), not auto_gap, _("Time between potions (seconds):"),
        3 if auto_gap else gap, 0.5, 120, decimal=True)
    return {"below_on": below_on, "below": below_ctrl, "gap_on": gap_on, "gap": gap_ctrl}


def save_potion_timing(p: dict[str, Any], kind: str, ui: PotionTiming) -> None:
    """The values of a potion_timing pair into the profile (ValueError on a bad number)."""
    gap = read_decimal(ui["gap"]) if ui["gap_on"].GetValue() else None
    p[kind + "_below"] = ui["below"].GetValue() if ui["below_on"].GetValue() else "auto"
    p[kind + "_cooldown"] = gap if gap is not None else "auto"


def _mark(v: object, default: float) -> float:
    """The profile's number, or default where it says auto (or nothing)."""
    return default if v in (None, "", "auto") else float(str(v))


def pet_care(panel: wx.Window, box: wx.Sizer, p: dict[str, Any]) -> PetCare:
    """Healing the pet, the pet's potions and its food. The
    same fields are on the character window's Travel and pets tab and on Advanced settings' Pets
    page: both edit one profile, and the character window reloads its copy when Advanced closes."""
    f = group(panel, box, _("Healing the pet"))
    pet_heal = f.check(_("Heal the pet with my healing &skill (Priest, Sorceress)"),
                       p.get("pet_heal_with_skill", True))
    pet_heal_below = f.number(_("Heal it when its HP is below (%):"), _mark(p.get("pet_heal_below"), 85), 1, 99)
    potions = {kind: potion_timing(group(panel, box, title), p, kind)
               for kind, title in (("pet_hp", _("Pet HP potions")), ("pet_mp", _("Pet MP potions")))}
    f = group(panel, box, _("Pet food"))
    food = p.get("pet_food_below", 70)
    food_on, food_below = f.optional(
        _("&Feed the pet a Rice Roll"), bool(food), _("When its amiability is below:"), food or 70, 1, 99)
    return {"pet_heal": pet_heal, "pet_heal_below": pet_heal_below, "potions": potions, "food_on": food_on,
            "food_below": food_below}


def save_pet_care(p: dict[str, Any], ui: PetCare) -> None:
    """pet_care's fields into the profile (ValueError on a bad number, with nothing changed)."""
    staged = dict(p)
    for kind, pui in ui["potions"].items():
        save_potion_timing(staged, kind, pui)
    staged["pet_heal_with_skill"] = ui["pet_heal"].GetValue()
    staged["pet_heal_below"] = ui["pet_heal_below"].GetValue()
    staged["pet_food_below"] = ui["food_below"].GetValue() if ui["food_on"].GetValue() else 0
    p.update(staged)


def _set_optional(box: wx.CheckBox, ctrl: wx.SpinCtrl | wx.TextCtrl, on: bool, value: float) -> None:
    box.SetValue(bool(on))
    if isinstance(ctrl, wx.SpinCtrl):
        ctrl.SetValue(int(value))
    else:
        ctrl.ChangeValue("%g" % float(value))
    ctrl.Enable(bool(on))
    enable_label(ctrl, bool(on))


def load_pet_care(ui: PetCare, p: dict[str, Any]) -> None:
    """Show the profile's values again (after Advanced settings changed them)."""
    ui["pet_heal"].SetValue(bool(p.get("pet_heal_with_skill", True)))
    ui["pet_heal_below"].SetValue(int(_mark(p.get("pet_heal_below"), 85)))
    for kind, pui in ui["potions"].items():
        below, gap = p.get(kind + "_below", "auto"), p.get(kind + "_cooldown", "auto")
        _set_optional(pui["below_on"], pui["below"], below not in (None, "", "auto"), _mark(below, 80))
        _set_optional(pui["gap_on"], pui["gap"], gap not in (None, "", "auto"), _mark(gap, 3))
    food = p.get("pet_food_below", 70)
    _set_optional(ui["food_on"], ui["food_below"], bool(food), food or 70)


def _tiles(v: float) -> str:
    return ("%.1f" % v).rstrip("0").rstrip(".")


def medal_list(p: dict[str, Any], key: str) -> list[dict[str, Any]]:
    """A saved medal list ([{"uid", "name"}]), the rows that can't be read left out."""
    got: object = p.get(key)
    rows: list[object] = list(cast("list[object]", got)) if isinstance(got, list) else []
    return [cast("dict[str, Any]", r) for r in rows if isinstance(r, dict) and cast("dict[str, Any]", r).get("uid") is not None]


def pull_label(p: dict[str, Any]) -> str:
    """The early-fire setting says what it adds to: the bot already fights from the class's base
    attack range (Bot.reach: just inside the base attack's range, or the range set by hand), so 0
    is "fire from there", not "walk into melee" as the old wording read."""
    r = p.get("attack_range", "auto")
    if isinstance(r, (int, float)) and r > 0:
        return _("Open fire up to this many tiles &early, beyond the {reach} tiles set above, while a monster "
                 "comes at you (0: wait until it is within {reach}):", reach=_tiles(r))
    scanned: dict[str, Any] = p.get("scan") or {}
    cls: str = scanned.get("class") or ""
    base = [x for x in combat.knowledge().get(cls, []) if x.get("role") == "base_attack" and x.get("range")]
    if base:
        skill = min(base, key=lambda x: x["range"])
        reach = combat.base_reach(skill["range"])
        return _("Open fire up to this many tiles &early, beyond the {reach} tiles the bot fights from "
                 "({skill} reaches {range}), while a monster comes at you (0: wait until it is within {reach}):",
                 reach=_tiles(reach), skill=skill["name"], range=_tiles(skill["range"]))
    return _("Open fire up to this many tiles &early, beyond your class's attack range, while a monster comes "
             "at you (0: wait until it is in range):")


OWN_SPEECH = ("", *settings.GAME_SPEECH_MODES)    # Overview: as the app says, then the modes
EXAMPLE_BOSS: dict[str, Any] = {"name": "Death Worm", "x": 105, "y": 100}    # the Bosses tab's example
EXAMPLE_BOSS_MAP = 5121                                                     # Wolf Prairie


class ProfileDialog(Dialog):
    def __init__(self, parent: wx.Window, character: str, game_folder: str = "") -> None:
        super().__init__(parent, title=_("Character settings - {name}", name=settings.profile_display(character)),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.character = character
        self.game_folder = game_folder
        self.p = settings.load_profile(character)
        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)
        self.overview_page(nb)
        self.fighting_page(nb)
        self.bosses_page(nb)
        self.potions_page(nb)
        self.travel_page(nb)
        panel, box = page(nb, _("Team"))
        self.team_ui = team_page(panel, box, self.p)
        self.talents_page(nb)
        self.medals_page(nb)
        self.triggers_page(nb)
        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        ok_cancel(self, root, _("Save"), extra=[(opens(_("Ad&vanced")), self.on_advanced),
                                               (opens(_("Copy from another character")), self.on_copy)])
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(640, 520))
        # Bound on the dialog, not the button: Enter in a text box sends OK to the dialog directly,
        # skipping a handler bound on the button (the dialog then closed without saving).
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.fill_from_scan()

    # ------------------------------------------------------------ pages
    def overview_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Overview"))
        labeled(panel, box, _("Saved account email:"),
                lambda w: wx.TextCtrl(w, value=self.p.get("login_email", ""), style=wx.TE_READONLY))
        self.known = labeled(panel, box, _("What the bot knows about this character:"),
                             lambda w: wx.TextCtrl(w, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 200)), 1)
        buttons(panel, box, (_("S&can now"), self.on_scan))
        f = group(panel, box, _("The game's own speech"))
        own = self.p.get("game_speech") or ""
        self.game_speech = f.choice(_("Mute this character's game's own &speech:"),
                                    [_("As File, Settings, Speech and language says"), _("While a bot runs in it"),
                                     _("Always"), _("Never"), _("Whenever its window isn't in front")],
                                    OWN_SPEECH.index(own) if own in OWN_SPEECH else 0)

    def fighting_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Fighting"))
        f = group(panel, box, _("Combat"))
        self.attack_style = f.choice(_("&Attack style:"), [_("Automatic, by class"), _("Walk up to the enemy"),
                                                           _("Stand still")],
                                     pick(STYLES, p.get("attack_style", "auto")))
        self.fight_beast = f.choice(_("Fight as &fusion beast:"), [""])
        pk = p["pk_mode"] + 1 if p.get("set_modes") else 0
        self.pk_mode = f.choice(_("&PK mode:"), [_("Leave as it is")] + [_(n) for n in PK_MODE_LABELS],
                                pk if 0 <= pk <= len(settings.PK_MODES) else 0)
        self.fight_back = f.check(_("Fight &back when attacked while walking (on a trip or to a monster)"),
                                  p["fight_back"])
        self.nearest_monster = f.check(_("Always fight the &nearest monster (off: melee picks a calm one beside a pack)"),
                                       p.get("nearest_monster", True))
        self.fight_locked = f.check(_("Fight monsters another player is already killing"),
                                    p.get("fight_locked", False))
        self.shoot_while_walking = f.check(_("Attack while moving"), p.get("shoot_while_walking", False))
        self.skills_by_slot = f.check(_("Press s&kills through the game, not the keyboard"),
                                      p.get("skills_by_slot", True))
        self.walk_diagonal = f.check(_("Walk d&iagonally across open ground (both direction keys at once)"),
                                     p.get("walk_diagonal", True))
        self.follow_arrows = f.check(_("Follow key walks with the movement keys"), p.get("follow_arrows", False))
        self.use_buffs = f.check(_("Keep the class's b&uffs up"), p.get("use_buffs", True))
        self.use_dispel = f.check(_("Re&move debuffs with the class's dispel"), p.get("use_dispel", True))
        self.use_combos = f.check(_("Use the &combos of the activated talents"), p.get("use_combos", True))
        self.fill_keys = f.check(_("Put needed skills and items on &empty keys (never on keys in use)"),
                                 p.get("fill_empty_keys", True))
        self.page_one = f.check(_("Use only the skills of page &1 (never turn to skill page 2)"),
                                p.get("skill_page_one", False))
        f = group(panel, box, _("Death"))
        self.crystals = f.check(_("Revive on the spot with &Resurrection Crystals"), p["use_resurrection_crystal"])
        self.death_stop, self.max_deaths = f.optional(
            _("Stop at a &death number I choose"), p.get("stop_on_deaths", True) and p["max_deaths"] > 0,
            _("Stop at death number:"), max(1, p["max_deaths"]), 1, 999)
        f = group(panel, box, _("Low HP"))
        now = 2 if p.get("flee_on_panic", False) else 1 if p["stop_on_panic"] else 0
        self.panic = f.choice(_("When HP stays &low:"), [
            _("Fight on"), _("Stop so I can take over"),
            _("Go to town with the hearthstone, heal and come back (while farming)")], now)
        self.panic_below = f.number(_("Low HP (%):"), p["panic_below"], 1, 99)
        self.panic_after = f.number(_("For (seconds):"), int(p["panic_after"]), 1, 120)

        def panic_on(_e: object = None) -> None:
            on = self.panic.GetSelection() > 0
            self.panic_below.Enable(on)
            self.panic_after.Enable(on)
        self.panic.Bind(wx.EVT_CHOICE, lambda e: (e.Skip(), panic_on()))
        panic_on()
        f = group(panel, box, _("Players who attack me"))
        self.say_players = f.check(_("Say when a player attacks me"), p.get("say_player_attacks", False))
        self.leave_players = f.check(_("Go to town with the hearthstone when a player attacks me"),
                                     p.get("leave_on_player_attack", False))
        f = group(panel, box, _("Corpses"))
        self.corpse_skill, self.corpse_vitality = f.optional(
            _("&Harvest the monsters we kill with the learned Draw Blood, Skinning or Cut Flesh"),
            p.get("corpse_skill", False),
            _("&Stop when Vitality is down to (0: until it runs out):"), p.get("corpse_keep_vitality", 0), 0, 100)
        # (the numbers are the engine's own: they can't drift from what the bot does)
        self.corpse_walk = f.check(
            _("Walk up to corpses further off, up to {reach} steps awa&y and {steps} steps of walking (off: only "
              "those within {near} steps of where the fight ended)", reach="%g" % corpses.WALK_REACH,
              steps="%g" % corpses.WALK_STEPS, near="%g" % corpses.REACH), p.get("corpse_walk", True))
        self.corpse_all = f.check(
            _("Harvest every fresh corpse in sight, not &just our kills (ours first; others only within {reach} "
              "steps, up to {most} after each kill)", reach="%g" % corpses.OTHERS_REACH,
              most="%g" % corpses.OTHERS_MOST), p.get("corpse_all", False))
        self.corpse_retry = f.check(_("One e&xtra try at a corpse an attack cut off"), p.get("corpse_retry", False))

        def corpse_on(_e: object = None) -> None:
            on = self.corpse_skill.GetValue()
            self.corpse_walk.Enable(on)
            self.corpse_all.Enable(on)
            self.corpse_retry.Enable(on)
        self.corpse_skill.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), corpse_on()))
        corpse_on()
        f = group(panel, box, _("Experience cards to keep running while farming (the strongest ticked one in the bag "
                                "first)"))
        ticked, _pause = xpcard.wanted(p)
        last_scan: dict[str, Any] = p.get("scan") or {}
        scanned_bag: list[dict[str, Any]] = last_scan.get("bag", [])
        scanned = [c[0] for c in xpcard.cards_in(scanned_bag)]
        kinds = sorted({*xpcard.KINDS, *ticked, *(round(k, 2) for k in scanned)})
        self.xp_cards = [(k, f.check(xpcard.name_of(k), k in ticked)) for k in kinds]
        self.xp_card_pause = f.check(_("Pause the card while a&way from the monsters: town trips, the walk back after a "
                                       "death, the way out of a dungeon, the end of farming (each pause costs a minute "
                                       "of the card; never in a dungeon)"), p.get("xp_card_pause", False))
        f = group(panel, box, _("Drop time and experience"))
        self.drop_stop, self.drop_keep = f.optional(
            _("Stop when the day's drop &time runs out"), p.get("stop_on_drop_time", True),
            _("Drop time to save (minutes):"), p.get("drop_keep_minutes", 0), 0, 1440)
        self.level_stop, self.level_keep = f.optional(
            _("Stop bef&ore the next level (never inside a dungeon: there it only says so)"),
            p.get("stop_before_level", False),
            _("Stop when the next level needs less than (experience):"),
            max(1, int(p.get("level_keep_xp", 100000) or 100000)), 1, settings.LEVEL_KEEP_MOST)
        f = group(panel, box, _("Gear"))
        self.repair = f.choice(_("Repair &gear:"), [
            _("Toolboxes from the bag, else the blacksmith"), _("Toolboxes from the bag only"), _("No repair")],
            pick(REPAIR_WITH, p.get("repair_with"), 1))      # a value of no choice: toolboxes only, as the bot reads it
        self.gear_stop = f.check(_("Stop if broken gear can't be repaired"), p.get("stop_when_gear_broken", True))
        self.repair.Bind(wx.EVT_CHOICE, lambda e: (e.Skip(), self.enable_gear_stop()))
        self.enable_gear_stop()

    def enable_gear_stop(self) -> None:
        """With no repair there is no stop for broken gear either: the box is greyed, its value kept."""
        self.gear_stop.Enable(REPAIR_WITH[max(0, self.repair.GetSelection())] != "off")

    def bosses_page(self, nb: wx.Notebook) -> None:
        """The Bosses tab (engine/bosses.py): the steps kept from a boss, what to do about one that
        keeps coming back, the demonized elites, the steps kept from a boss we fight
        (engine/bossrange), and the chat rooms told of each boss seen, in the bot's words or the
        player's own. It was a group at the bottom of Advanced, Fighting, where
        players didn't think of looking. The leaving boxes are off while bosses aren't kept away
        from, the wait's while the map isn't left."""
        p = self.p
        panel, box = page(nb, _("Bosses"))
        f = group(panel, box, _("Keeping away"))
        keep = p.get("boss_distance", 40)
        self.boss_on, self.boss_keep = f.optional(
            _("Keep away from &bosses"), bool(keep), _("Steps to keep from a boss:"), keep or 40, 5, 150)
        self.boss_leave, self.boss_walk_offs = f.optional(
            _("&Leave the map for a while when a boss keeps coming back"), bool(p.get("boss_leave", True)),
            _("Walk away from it this many times within 5 minutes before leaving (0: leave at once):"),
            p.get("boss_walk_offs", 3), 0, 20)
        self.boss_away_first = f.number(_("First &wait away from the map (seconds):"),
                                        p.get("boss_away_first", 60), 10, 3600)
        self.boss_away_most = f.number(_("Longest wait: it doubles each time the boss is still t&here (seconds):"),
                                       p.get("boss_away_most", 300), 10, 7200)
        self.boss_away_farm = f.check(_("Fight on the way out and farm the map waited on, when its &monsters "
                                        "are no stronger than the farm's"), p.get("boss_away_farm", True))
        self.skip_elites = f.check(_("Leave demon&ized elites alone (they still get fought when they attack)"),
                                   p.get("skip_demonized_elites", False))
        f = group(panel, box, _("While fighting a boss"))
        self.boss_fight_keep, self.boss_fight_steps = f.optional(
            _("Keep my &distance while fighting a boss"), bool(p.get("boss_fight_keep", False)),
            _("Steps to keep from a boss you fight:"), p.get("boss_fight_steps") or 19, 5, 30)
        f = group(panel, box, _("Telling other players"))
        ticked = bosses.notice_rooms(p)
        self.boss_rooms = [(room, f.check(label, room in ticked)) for room, label in (     # bosses.NOTICE_ROOMS
            (4, _("Tell the &Team chat of each boss seen")),
            (3, _("Tell the &Gang chat of each boss seen")),
            (5, _("Tell the I&nternational chat of each boss seen")),
            (0, _("Tell the Gl&obal chat of each boss seen (the whole server reads it)")))]
        self.boss_text = f.text(_("&Your own line, with %boss%, %map% and %pos% for the boss, the map and where "
                                  "it stands (empty: the bot's line, in English):"), p.get("boss_notice_text", ""))
        self.boss_example = f.readonly(_("What the chat gets, for example:"))
        self.boss_text.Bind(wx.EVT_TEXT, lambda e: (e.Skip(), self.show_boss_example()))
        self.show_boss_example()

        def sync(evt: wx.Event | None = None) -> None:
            on = self.boss_on.GetValue()
            leave = on and self.boss_leave.GetValue()
            self.boss_leave.Enable(on)
            for ctrl in (self.boss_walk_offs, self.boss_away_first, self.boss_away_most):
                ctrl.Enable(leave)
                enable_label(ctrl, leave)
            self.boss_away_farm.Enable(leave)
            if evt is not None:
                evt.Skip()                # Form.optional's handler still runs: it enables the field beside the box
        self.boss_on.Bind(wx.EVT_CHECKBOX, sync)
        self.boss_leave.Bind(wx.EVT_CHECKBOX, sync)
        sync()

    def show_boss_example(self) -> None:
        """The line a boss seen would give, written as the player's own line is now."""
        self.boss_example.SetValue(bosses.notice_text(EXAMPLE_BOSS, EXAMPLE_BOSS_MAP, self.boss_text.GetValue()))

    def potions_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Potions"))
        self.potion_ui: dict[str, PotionPick] = {}
        for kind, title in (("hp", _("HP")), ("mp", _("MP"))):
            f = group(panel, box, title)
            if kind == "mp":
                self.mp_use = f.check(_("Use &MP potions"), p.get("mp_use", True))
                self.mp_use.Bind(wx.EVT_CHECKBOX, lambda e: self.enable_mp())
            choice = f.choice(_("&HP potion:") if kind == "hp" else _("M&P potion:"), [""])
            if kind == "hp":
                self.heal_skill = f.check(_("Heal with the class's o&wn heal skill (Sorceress, Priest); "
                                            "red potions only below the HP set in Advanced, Low HP"),
                                          p.get("heal_with_skill", True))
            about = f.readonly(_("Plan:"), lines=4 if kind == "hp" else 2)      # (HP's has the heal skill's sentence too)
            self.potion_ui[kind] = {"choice": choice, "about": about, "values": []}
            choice.Bind(wx.EVT_CHOICE, self.potion_shower(kind))
        f = group(panel, box, _("Running out"))
        self.potions_out = f.check(_("Stop when the potions run &out (not red ones for a healer with blue potions, "
                                     "nor while a restock rule brings more)"),
                                   p.get("stop_when_out_of_potions", True))
        self.practise_out = f.check(_("Before stopping, practise in the secret &room (no potions needed there; room "
                                      "and assistant: Tools, Daily chores, Secret room)"),
                                    p.get("practise_when_out_of_potions", False))
        self.potions_out.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), self.enable_practise()))
        self.enable_practise()
        f = group(panel, box, _("Checking vitals"))
        self.health_only_in_combat = f.check(
            _("Ask for HP, MP and the pet's vitals only at the start and in &combat"),
            p.get("health_only_in_combat", False),
        )

    def travel_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Travel and pets"))
        f = group(panel, box, _("Travel"))
        self.speed_beast = f.choice(_("&Travel on fusion beast (None: Walk to and poisoned ground still ride):"), [""])
        self.end_hearth = f.check(_("To end on a map without monsters, go home with the &hearthstone first (off: walk "
                                    "there)"), p.get("end_with_hearthstone", False))
        self.pet_list = labeled(panel, box, _("P&ets (ticked ones come out, first ready one first):"),
                                lambda w: wx.CheckListBox(w, size=wx.Size(-1, 120)), 1)
        buttons(panel, box, (_("Move &up"), lambda e: self.move_pet(-1)),
                (_("Move &down"), lambda e: self.move_pet(1)))
        # the keys and the menu every list has: Alt+Up and Alt+Down move a pet (Space ticks it, as a list of
        # check boxes does; Enter stays the window's own)
        self.pet_gestures = ListGestures(self.pet_list, [
            Act("up", _("Move &up"), lambda: self.move_pet(-1)),
            Act("down", _("Move &down"), lambda: self.move_pet(1)),
        ], size=lambda: len(self.pets))
        f = Form(panel)
        self.pet_best = f.check(_("With no pet ticked, take out my h&ighest pet"), p.get("pet_best", False))
        self.pet_recall = f.check(_("Put the pet &away when the run ends"), p["pet_recall_at_end"])
        box.Add(f.grid, 0, wx.TOP, 10)
        self.pet_care = pet_care(panel, box, p)

    def talents_page(self, nb: wx.Notebook) -> None:
        """Other talents for farming, put on at a talent master, and the usual ones back at the end."""
        p = self.p
        panel, box = page(nb, _("Talents"))
        note = wx.StaticText(panel, label=_(
            "A talent master (a city officer, such as Chancellor Bren or Guard Captain Suke) can switch talents. "
            "Each reset costs 200 arnebia for every talent point the talents put on take, even when nothing "
            "changes, so the bot only goes when the talents on aren't the ones ticked."))
        note.Wrap(600)
        box.Add(note, 0, wx.BOTTOM, 8)
        f = Form(panel)
        self.farm_talents = f.check(_("&Change the talents for farming, at the nearest talent master, before a "
                                      "plan or script that farms sets out"), p.get("farm_talents", False))
        box.Add(f.grid, 0, wx.BOTTOM, CONTROL_GAP)
        self.farm_talent_list = labeled(panel, box, _("Talents to &farm with:"),
                                        lambda w: wx.CheckListBox(w, size=wx.Size(-1, 120)), 1)
        f = Form(panel)
        self.talents_back = f.check(_("Put the &usual talents back when the run ends by itself in a town with a "
                                      "talent master (no trip for it)"), p.get("talents_back", False))
        box.Add(f.grid, 0, wx.TOP | wx.BOTTOM, CONTROL_GAP)
        self.usual_talent_list = labeled(panel, box, _("U&sual talents:"),
                                         lambda w: wx.CheckListBox(w, size=wx.Size(-1, 120)), 1)
        buttons(panel, box, (_("&Tick the talents that are on now, in both lists"), self.on_talents_now))
        self.talent_names: list[str] = []

        def enable(_e: object = None) -> None:
            on = self.farm_talents.GetValue()
            self.farm_talent_list.Enable(on)
            self.talents_back.Enable(on)
            self.usual_talent_list.Enable(on and self.talents_back.GetValue())
        self.farm_talents.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), enable()))
        self.talents_back.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), enable()))
        self.enable_talents = enable

    def fill_talents(self) -> None:
        """The learned talents (the last scan, and any ticked before) in both lists, each one's tick
        as saved; "(on now)" after those the last scan saw on, "(not learned)" after a ticked one the
        last scan didn't see (the bot leaves it out)."""
        p = self.p
        s: dict[str, Any] = p.get("scan") or {}
        scanned: list[object] = list(s.get("talents") or [])
        scanned_on: list[object] = list(s.get("active_talents") or [])
        learned = [str(n) for n in scanned if n]           # (a nameless row: skipped)
        on = {str(n) for n in scanned_on if n}
        if self.talent_names:            # Scan now again: the ticks made since the window opened stay
            farm, usual = self.ticked_talents(self.farm_talent_list), self.ticked_talents(self.usual_talent_list)
        else:
            farm = list(p.get("farm_talent_list") or [])
            usual = list(p.get("usual_talent_list") or [])
        names = list(dict.fromkeys(learned + farm + usual))
        self.talent_names = names
        labels = [_("{talent} (on now)", talent=n) if n in on
                  else _("{talent} (not learned)", talent=n) if learned and n not in learned else n for n in names]
        for box, ticked in ((self.farm_talent_list, farm), (self.usual_talent_list, usual)):
            box.Set(labels)
            for i, n in enumerate(names):
                box.Check(i, n in ticked)
        self.enable_talents()

    def on_talents_now(self, _evt: object = None) -> None:
        """Both lists ticked as the talents on now, from the last scan (Scan now first for a fresh one)."""
        s: dict[str, Any] = self.p.get("scan") or {}
        on: set[str] = set(s.get("active_talents") or [])
        if not s.get("talents"):
            self.talents_unknown()
            return
        for box in (self.farm_talent_list, self.usual_talent_list):
            for i, n in enumerate(self.talent_names):
                box.Check(i, n in on)

    def talents_unknown(self) -> None:
        show_control(self.farm_talent_list)
        error(self, _("The talents aren't known yet: log in to this character in the game and press Scan now "
                      "on the Overview page."))

    def ticked_talents(self, box: wx.CheckListBox) -> list[str]:
        return [n for i, n in enumerate(self.talent_names) if box.IsChecked(i)]

    def medals_page(self, nb: wx.Notebook) -> None:
        """Other medals for farming, and the usual ones again at the end - no NPC, no cost."""
        p = self.p
        panel, box = page(nb, _("Medals"))
        note = wx.StaticText(panel, label=_(
            "Medals are changed from the bag wherever the character is, at no cost. A medal of a kind already "
            "worn takes its place, and each medal waits about 10 seconds after its own last change. The "
            "Contribution Medals all share a name: each one shows its bonus once a run has read it."))
        note.Wrap(600)
        box.Add(note, 0, wx.BOTTOM, 8)
        f = Form(panel)
        self.farm_medals = f.check(_("&Change the medals for farming, before a plan or script that farms sets out "
                                     "(the medals not ticked come off)"), p.get("farm_medals", False))
        box.Add(f.grid, 0, wx.BOTTOM, CONTROL_GAP)
        self.farm_medal_list = labeled(panel, box, _("Medals to &farm with:"),
                                       lambda w: wx.CheckListBox(w, size=wx.Size(-1, 120)), 1)
        f = Form(panel)
        self.medals_back = f.check(_("Put the &usual medals back on when the run ends by itself, wherever it ends"),
                                   p.get("medals_back", False))
        box.Add(f.grid, 0, wx.TOP | wx.BOTTOM, CONTROL_GAP)
        self.usual_medal_list = labeled(panel, box, _("U&sual medals:"),
                                        lambda w: wx.CheckListBox(w, size=wx.Size(-1, 120)), 1)
        buttons(panel, box, (_("&Tick the medals worn now, in both lists"), self.on_medals_now))
        self.medal_rows: list[dict[str, Any]] = []

        def enable(_e: object = None) -> None:
            on = self.farm_medals.GetValue()
            self.farm_medal_list.Enable(on)
            self.medals_back.Enable(on)
            self.usual_medal_list.Enable(on and self.medals_back.GetValue())
        self.farm_medals.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), enable()))
        self.medals_back.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), enable()))
        self.enable_medals = enable

    def fill_medals(self) -> None:
        """The character's medals (the last scan, and any ticked before) in both lists, by their id,
        each with its bonus when known, "(worn now)" or "(not in the bag)"."""
        p = self.p
        s: dict[str, Any] = p.get("scan") or {}
        scanned: list[object] = list(s.get("medals") or [])
        rows = [r for r in (cast("dict[str, Any]", x) for x in scanned if isinstance(x, dict)) if r.get("uid") is not None]
        if self.medal_rows:             # Scan now again: the ticks made since the window opened stay
            farm, usual = self.ticked_medals(self.farm_medal_list), self.ticked_medals(self.usual_medal_list)
        else:
            farm, usual = medal_list(p, "farm_medal_list"), medal_list(p, "usual_medal_list")
        seen = {int(r["uid"]) for r in rows}
        known = [dict(r, missing=False) for r in rows]
        for r in farm + usual:
            if int(r["uid"]) not in seen:
                seen.add(int(r["uid"]))
                known.append({"uid": int(r["uid"]), "name": str(r.get("name") or r["uid"]), "worn": False, "missing": True})
        self.medal_rows = known
        bonus = medals.bonuses()
        labels: list[str] = []
        for r in known:
            text = medals.display(str(r["name"]))
            if bonus.get(str(r["uid"])):
                text = "%s (%s)" % (text, bonus[str(r["uid"])])
            if r["missing"]:
                text = _("{medal} (not in the bag)", medal=text)
            elif r.get("worn"):
                text = _("{medal} (worn now)", medal=text)
            labels.append(text)
        farm_ids = {int(r["uid"]) for r in farm}
        usual_ids = {int(r["uid"]) for r in usual}
        for box, ticked in ((self.farm_medal_list, farm_ids), (self.usual_medal_list, usual_ids)):
            box.Set(labels)
            for i, r in enumerate(known):
                box.Check(i, int(r["uid"]) in ticked)
        self.enable_medals()

    def on_medals_now(self, _evt: object = None) -> None:
        """Both lists ticked as the medals worn now, from the last scan (Scan now first for a fresh one)."""
        if not self.medal_rows:
            self.medals_unknown()
            return
        for box in (self.farm_medal_list, self.usual_medal_list):
            for i, r in enumerate(self.medal_rows):
                box.Check(i, bool(r.get("worn")) and not r.get("missing"))

    def medals_unknown(self) -> None:
        scan_now: dict[str, Any] = self.p.get("scan") or {}
        if "medals" in scan_now:         # scanned since medals are read: there are none
            show_control(self.farm_medal_list)
            error(self, _("The last scan found no medal on this character, worn or in the bag."))
            return
        show_control(self.farm_medal_list)
        error(self, _("The medals aren't known yet: log in to this character in the game and press Scan now "
                      "on the Overview page."))

    def ticked_medals(self, box: wx.CheckListBox) -> list[dict[str, Any]]:
        return [{"uid": int(r["uid"]), "name": str(r["name"])} for i, r in enumerate(self.medal_rows) if box.IsChecked(i)]

    def triggers_page(self, nb: wx.Notebook) -> None:
        """Independent, ordered preparation and completion sequences."""
        panel, box = page(nb, _("Triggers"))
        notebook = tabs(panel)
        box.Add(notebook, 1, wx.EXPAND)
        self.trigger_editors: dict[str, SequenceEditor] = {}
        for stage in triggers.STAGES:
            child, body = page(notebook, _("Before farming") if stage == "before" else _("After farming"))
            try:
                cfg = triggers.sequence(self.p, stage)
            except ValueError as e:
                # a saved list that can't be read (a hand-edited profile): shown from the old
                # ticks instead, so the window still opens; OK saves a good list over it
                legacy = {k: v for k, v in self.p.items() if k != "trigger_sequences"}
                cfg = triggers.sequence(legacy, stage)
                wx.CallAfter(error, self, _("The saved {stage} list couldn't be read ({err}). It is shown from the "
                                            "old trigger ticks; OK saves this list in its place.",
                                            stage=_("Before farming") if stage == "before" else _("After farming"),
                                            err=e))
            if stage == "before":
                self.skip_before = wx.CheckBox(child, label=_(
                    "Skip this list when the run starts on its first farming &map, or next to it"))
                self.skip_before.SetValue(bool(self.p.get("skip_before_on_farm", True)))
                body.Add(self.skip_before, 0, wx.BOTTOM, CONTROL_GAP)
            editor = SequenceEditor(child, cfg, keyboard_names=tuple(keyboard.names(self.p)))
            self.trigger_editors[stage] = editor
            body.Add(editor, 1, wx.EXPAND)
        note = wx.StaticText(panel, label=_("Actions run from top to bottom. A Before action that must succeed also prevents farming when it fails. After runs automatically only when farming ends by itself."))
        note.Wrap(600)
        box.Add(note, 0, wx.TOP, 8)

    # ------------------------------------------------------------ from the scan
    def potion_shower(self, kind: str) -> Handler:
        """A potion choice's handler: the plan line for what is chosen now."""
        return lambda e: self.show_potion(kind)

    def fill_from_scan(self) -> None:
        p = self.p
        s: dict[str, Any] = p.get("scan") or {}
        self.known.ChangeValue(scan.summary(s) or _("Not scanned yet. Log in to this character in the game "
                                                   "and press Scan now. The bot also scans when a run starts."))
        beasts: list[dict[str, Any]] = s.get("beasts", [])
        swift = [b for b in beasts if b["kind"] == "swift"]
        fierce = [b for b in beasts if b["kind"] == "fierce"]
        self.speed_values = ["auto", "none"] + [b["name"] for b in swift]
        self.speed_labels = [_("The fastest one"), _("None")] + \
                            [_("{name} (speed +{speed}, level {level})", **b) for b in swift]
        sel: str = p["speed_beast"]
        if sel not in self.speed_values:      # a beast the latest scan didn't see: keep the choice
            self.speed_values.append(sel)
            self.speed_labels.append(sel)
        self.speed_beast.Set(self.speed_labels)
        self.speed_beast.SetSelection(self.speed_values.index(sel))
        self.fight_values = ["none", "auto"] + [b["name"] for b in fierce]
        self.fight_labels = [_("None"), _("The strongest one")] + \
                            [_("{name} (level {level})", **b) for b in fierce]
        sel = p["fight_beast"]
        if sel not in self.fight_values:
            self.fight_values.append(sel)
            self.fight_labels.append(sel)
        self.fight_beast.Set(self.fight_labels)
        self.fight_beast.SetSelection(self.fight_values.index(sel))
        chosen: list[dict[str, Any]] = p.get("pets", [])
        self.pets = [dict(x) for x in chosen]
        scanned_pets: list[str] = s.get("pets", [])
        for name in scanned_pets:
            if name not in {x["name"] for x in self.pets}:
                self.pets.append({"name": name, "use": False})
        self.show_pets()
        self.fill_potions()
        self.fill_xp_cards()
        self.fill_talents()
        self.fill_medals()

    def fill_xp_cards(self) -> None:
        """One tick per kind of experience card, weakest first, each with what the last scan saw of
        it in the bag. A ticked kind that ran out stays ticked: the next one looted is used."""
        s: dict[str, Any] = self.p.get("scan") or {}
        have = {round(power, 2): count for power, _name, count in xpcard.cards_in(s.get("bag", []))}
        for kind, box in self.xp_cards:
            n = have.get(kind, 0)
            box.SetLabel(_("{card} ({n} in the bag)", card=xpcard.name_of(kind), n=n) if n
                         else _("{card} (none in the bag)", card=xpcard.name_of(kind)))

    def fill_potions(self) -> None:
        """Potion choices from the last scan: what is on the hotkeys and in the bag."""
        p = self.p
        s: dict[str, Any] = p.get("scan") or {}
        have: dict[str, list[str | None]] = {}
        hotkeys: list[dict[str, Any]] = s.get("hotkeys", [])
        for h in hotkeys:
            if h.get("item") and h.get("count"):
                have.setdefault(h["item"], []).append(h.get("key"))
        rows: list[dict[str, Any]] = s.get("bag", [])
        bag: dict[str, int] = {b["name"]: b.get("count", 0) for b in rows if "potion" in b["name"].lower()}
        older: list[str] = s.get("potions_in_bag", [])
        for n in older:      # older scans: names only
            bag.setdefault(n, 0)
        for kind, colour in (("hp", ("red",)), ("mp", ("blue", "magic"))):
            ui = self.potion_ui[kind]
            names = sorted({n for n in list(have) + list(bag) if "potion" in n.lower() and "pet" not in n.lower()
                            and any(c in n.lower() for c in colour)})
            want: str = p.get(kind + "_potion", "auto") or "auto"
            if want != "auto" and want not in names:
                names.append(want)
            ui["values"] = ["auto"] + names
            labels = [_("The best one on my hotkeys")]
            for n in names:
                where = (_("key {key}", key=", ".join(k for k in have[n] if k)) if n in have
                         else _("in the bag, not on a hotkey"))
                labels.append(_("{item} ({count}, {where})", item=n, count=bag.get(n, 0), where=where))
            ui["choice"].Set(labels)
            ui["choice"].SetSelection(ui["values"].index(want) if want in ui["values"] else 0)
            self.show_potion(kind)
        self.enable_mp()

    def enable_mp(self) -> None:
        on = self.mp_use.GetValue()
        mp = self.potion_ui["mp"]
        for c in (mp["choice"], mp["about"]):
            c.Enable(on)
            enable_label(c, on)

    def enable_practise(self) -> None:
        """Practising comes at the stop for want of potions: with no such stop there is nothing to choose."""
        self.practise_out.Enable(self.potions_out.GetValue())

    def show_potion(self, kind: str) -> None:
        ui = self.potion_ui[kind]
        what = kind.upper()
        s: dict[str, Any] = self.p.get("scan") or {}
        name: str | None = ui["values"][max(0, ui["choice"].GetSelection())]
        if name == "auto":
            hotkeys: list[dict[str, Any]] = s.get("hotkeys", [])
            hot: list[str] = [h["item"] for h in hotkeys if h.get("item") and h.get("count")
                   and "pet" not in h["item"].lower()
                   and any(c in h["item"].lower() for c in (("red",) if kind == "hp" else ("blue", "magic")))]
            rank = ("small", "medium", "large", "super", "potent")
            name = max(hot, key=lambda n: max([i for i, w in enumerate(rank) if w in n.lower()] or [0]), default=None)
        if not name:
            ui["about"].ChangeValue(_("No {what} potion on your hotkeys. Put one on a hotkey and scan, "
                                      "or choose one from the bag.", what=what))
            return
        text = potions.describe(name, what)
        inf = potions.info(name)
        top = s.get("maxhp") if kind == "hp" else None
        custom = self.p.get(kind + "_below", "auto")
        if inf and top and custom in (None, "", "auto"):
            text += " " + _("With your {top} max HP that is below {pct}%.", top=top,
                            pct="%.0f" % potions.mark(inf, top))
        if kind == "hp":      # (a class with a heal skill of its own drinks red potions on a different mark)
            text += " " + _("With the heal skill box above ticked, a class that has one drinks red potions only "
                            "below the HP set in Advanced, Low HP.")
        ui["about"].ChangeValue(text)

    def show_pets(self, select: int = 0) -> None:
        self.pet_list.Set([x["name"] for x in self.pets])
        for i, x in enumerate(self.pets):
            self.pet_list.Check(i, bool(x["use"]))
        if self.pets:
            self.pet_list.SetSelection(max(0, min(select, len(self.pets) - 1)))

    def read_pets(self) -> None:
        for i, x in enumerate(self.pets):
            x["use"] = self.pet_list.IsChecked(i)

    def move_pet(self, step: int) -> None:
        i = self.pet_list.GetSelection()
        j = i + step
        if i < 0 or not 0 <= j < len(self.pets):
            return
        self.read_pets()
        self.pets[i], self.pets[j] = self.pets[j], self.pets[i]
        self.show_pets(j)
        self.pet_list.SetFocus()

    # ------------------------------------------------------------ buttons
    def on_scan(self, _evt: wx.Event) -> None:
        pid = next((g[0] for g in games() if settings.is_profile_of(g[1], self.character)), None)
        if pid is None:
            error(self, _("{name} isn't logged in to a game that has the agent.", name=settings.profile_display(self.character)))
            return
        speech.speak(_("Reading the game..."), interrupt=True)     # the window waits for the game meanwhile
        try:
            with wx.BusyCursor(), AgentLink(pid=pid, timeout=5) as a:
                s = scan.scan(a, self.game_folder)
        except (AgentError, OSError, ValueError) as e:
            error(self, _("Couldn't read the game: {err}", err=e))
            return
        self.read_pets()
        self.p["pets"] = self.pets
        self.read_choices()
        scan.apply(self.p, s)
        self.fill_from_scan()
        info(self, _("Scan complete."))

    def read_choices(self) -> None:
        """The mount, battle beast and potion choices as the window shows them, into the profile (not saved):
        fill_from_scan shows the profile's again, so a choice made since the window opened has to be in it."""
        p = self.p
        p["speed_beast"] = self.speed_values[max(0, self.speed_beast.GetSelection())]
        p["fight_beast"] = self.fight_values[max(0, self.fight_beast.GetSelection())]
        for kind, ui in self.potion_ui.items():
            p[kind + "_potion"] = ui["values"][max(0, ui["choice"].GetSelection())]

    def on_advanced(self, _evt: wx.Event) -> None:
        try:
            save_pet_care(self.p, self.pet_care)      # Advanced shows the profile: what is typed here, not saved yet, too
        except ValueError as e:
            error(self, str(e))
            return
        with AdvancedDialog(self, self.character, self.p, self.game_folder) as d:
            if d.ShowModal() == wx.ID_OK:
                for kind in ("hp", "mp"):
                    self.show_potion(kind)
                load_pet_care(self.pet_care, self.p)
                if d.fighting_reset:
                    self.show_fighting()

    # ------------------------------------------------------------ copy from another character
    def on_copy(self, _evt: object = None) -> None:
        """Copy one character's Before or After farming list, fighting or team settings to this one.
        Nothing is kept until Save."""
        others = other_characters(self.character)
        if not others:
            info(self, _("No other character has settings yet."))
            return
        with CopyFromDialog(self, others, COPY_PARTS) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            source, parts, replace = d.picked()
        theirs = settings.load_profile(source)
        with_skills = profilecopy.same_class(self.p, theirs)
        if "fighting" in parts and not with_skills:
            if not ask(self, _("{name} is a {theirs}, this character a {mine}: each skill's use isn't copied (the "
                               "skills differ), only the other fighting settings. Go on?",
                               name=settings.profile_display(source), theirs=profilecopy.class_of(theirs),
                               mine=profilecopy.class_of(self.p)), _("Copy from another character")):
                return
        try:
            lines = self.copy_parts(theirs, parts, replace, with_skills)
        except ValueError as e:         # its Before or After list can't be read (an edited file)
            error(self, _("{name}'s settings couldn't be copied: {err}", name=settings.profile_display(source), err=e))
            return
        info(self, _("From {name}:\n{lines}\n\nNothing is kept until you save.",
                     name=settings.profile_display(source), lines="\n".join(lines)),
             _("Copy from another character"))

    def copy_parts(self, theirs: dict[str, Any], parts: Sequence[str], replace: bool, with_skills: bool) -> list[str]:
        """Put the other character's parts into this window (not saved), and say what changed."""
        lines: list[str] = []
        # both lists are worked out before either is replaced: a list that can't be read (a ValueError)
        # leaves the window as it was, not half copied
        mine = dict(self.p, trigger_sequences={s: e.value() for s, e in self.trigger_editors.items()})
        worked = {stage: profilecopy.steps(mine, theirs, stage, replace) for stage in triggers.STAGES if stage in parts}
        for stage in triggers.STAGES:
            if stage not in worked:
                continue
            editor = self.trigger_editors[stage]
            editor.rows, added, same = worked[stage]
            editor.fill()
            if stage == "before":
                self.skip_before.SetValue(bool(theirs.get("skip_before_on_farm", self.skip_before.GetValue())))
            what = _("Before farming list") if stage == "before" else _("After farming list")
            lines.append(_("{list}: {added} put in, {same} already there", list=what, added=added, same=same))
        if "fighting" in parts:
            self.p.update(profilecopy.fighting(theirs, with_skills))
            self.show_fighting()
            lines.append(_("Attack settings and skill use: set as theirs") if with_skills
                         else _("Attack settings: set as theirs, but not each skill's use"))
        if "team" in parts:
            self.p.update(profilecopy.team(theirs))
            load_team(self.team_ui, self.p)
            lines.append(_("Team settings: set as theirs (not Team Monster Hunting)"))
        return lines

    def show_fighting(self) -> None:
        """This page's fighting choices again, from the profile (after Advanced reset them)."""
        p = self.p
        self.attack_style.SetSelection(pick(STYLES, p.get("attack_style", "auto")))
        for key, box in (("fight_back", self.fight_back), ("nearest_monster", self.nearest_monster),
                         ("fight_locked", self.fight_locked), ("shoot_while_walking", self.shoot_while_walking),
                         ("skills_by_slot", self.skills_by_slot), ("use_buffs", self.use_buffs),
                         ("use_dispel", self.use_dispel), ("use_combos", self.use_combos),
                         ("fill_empty_keys", self.fill_keys), ("skill_page_one", self.page_one)):
            box.SetValue(bool(p.get(key, settings.PROFILE_DEFAULTS[key])))

    def on_ok(self, _evt: wx.Event) -> None:
        p = self.p
        p["attack_style"] = STYLES[max(0, self.attack_style.GetSelection())]
        p["fight_beast"] = self.fight_values[max(0, self.fight_beast.GetSelection())]
        mode = self.pk_mode.GetSelection()
        p["set_modes"] = mode > 0
        if mode > 0:
            p["pk_mode"] = mode - 1
        p["fight_back"] = self.fight_back.GetValue()
        p["nearest_monster"] = self.nearest_monster.GetValue()
        p["fight_locked"] = self.fight_locked.GetValue()
        p["shoot_while_walking"] = self.shoot_while_walking.GetValue()
        p["skills_by_slot"] = self.skills_by_slot.GetValue()
        p["walk_diagonal"] = self.walk_diagonal.GetValue()
        p["follow_arrows"] = self.follow_arrows.GetValue()
        p["use_buffs"] = self.use_buffs.GetValue()
        p["use_dispel"] = self.use_dispel.GetValue()
        p["use_combos"] = self.use_combos.GetValue()
        p["fill_empty_keys"] = self.fill_keys.GetValue()
        p["skill_page_one"] = self.page_one.GetValue()
        p["boss_distance"] = self.boss_keep.GetValue() if self.boss_on.GetValue() else 0
        p["boss_leave"] = self.boss_leave.GetValue()
        p["boss_walk_offs"] = self.boss_walk_offs.GetValue()
        p["boss_away_first"] = self.boss_away_first.GetValue()
        p["boss_away_most"] = max(self.boss_away_first.GetValue(), self.boss_away_most.GetValue())
        p["boss_away_farm"] = self.boss_away_farm.GetValue()
        p["skip_demonized_elites"] = self.skip_elites.GetValue()
        p["boss_fight_keep"] = self.boss_fight_keep.GetValue()
        p["boss_fight_steps"] = self.boss_fight_steps.GetValue()
        p["boss_notice_rooms"] = [room for room, box in self.boss_rooms if box.GetValue()]
        p["boss_notice_text"] = " ".join(self.boss_text.GetValue().split())
        p["game_speech"] = OWN_SPEECH[max(0, self.game_speech.GetSelection())]
        p["use_resurrection_crystal"] = self.crystals.GetValue()
        p["stop_on_deaths"] = self.death_stop.GetValue()
        p["max_deaths"] = self.max_deaths.GetValue()
        p["stop_on_panic"] = self.panic.GetSelection() == 1
        p["flee_on_panic"] = self.panic.GetSelection() == 2
        p["panic_below"] = self.panic_below.GetValue()
        p["panic_after"] = float(self.panic_after.GetValue())
        p["say_player_attacks"] = self.say_players.GetValue()
        p["leave_on_player_attack"] = self.leave_players.GetValue()
        p["corpse_skill"] = self.corpse_skill.GetValue()
        p["corpse_keep_vitality"] = self.corpse_vitality.GetValue()
        p["corpse_walk"] = self.corpse_walk.GetValue()
        p["corpse_all"] = self.corpse_all.GetValue()
        p["corpse_retry"] = self.corpse_retry.GetValue()
        p["xp_cards"] = [kind for kind, box in self.xp_cards if box.GetValue()]
        p["xp_card_pause"] = self.xp_card_pause.GetValue()
        p["stop_on_drop_time"] = self.drop_stop.GetValue()
        p["drop_keep_minutes"] = self.drop_keep.GetValue()
        p["stop_before_level"] = self.level_stop.GetValue()
        p["level_keep_xp"] = self.level_keep.GetValue()
        p["repair_with"] = REPAIR_WITH[self.repair.GetSelection()]
        p["stop_when_gear_broken"] = self.gear_stop.GetValue()
        for kind, ui in self.potion_ui.items():
            chosen = ui["values"][max(0, ui["choice"].GetSelection())]
            if chosen != p.get(kind + "_potion"):
                p[kind + "_key"] = "auto"      # another potion: its key is the one of its hotkey slot
            p[kind + "_potion"] = chosen
        p["mp_use"] = self.mp_use.GetValue()
        p["heal_with_skill"] = self.heal_skill.GetValue()
        p["stop_when_out_of_potions"] = self.potions_out.GetValue()
        p["practise_when_out_of_potions"] = self.practise_out.GetValue()
        p["health_only_in_combat"] = self.health_only_in_combat.GetValue()
        p["speed_beast"] = self.speed_values[max(0, self.speed_beast.GetSelection())]
        p["end_with_hearthstone"] = self.end_hearth.GetValue()
        p["trigger_sequences"] = triggers.lists(self.p, {stage: editor.value() for stage, editor in self.trigger_editors.items()})
        p["skip_before_on_farm"] = self.skip_before.GetValue()
        self.read_pets()
        p["pets"] = self.pets
        p["pet_best"] = self.pet_best.GetValue()
        p["pet_recall_at_end"] = self.pet_recall.GetValue()
        farm_talents, usual_talents = self.ticked_talents(self.farm_talent_list), self.ticked_talents(self.usual_talent_list)
        if self.farm_talents.GetValue() and not self.talent_names:
            self.talents_unknown()          # nothing to tick yet: a scan first
            return
        if self.farm_talents.GetValue() and not farm_talents:
            show_control(self.farm_talent_list)
            error(self, _("Tick the talents to farm with on the Talents page, or untick Change the talents for farming."))
            return
        if self.farm_talents.GetValue() and self.talents_back.GetValue() and not usual_talents:
            show_control(self.usual_talent_list)
            error(self, _("Tick the usual talents on the Talents page, or untick Put the usual talents back."))
            return
        farm_medals, usual_medals = self.ticked_medals(self.farm_medal_list), self.ticked_medals(self.usual_medal_list)
        if self.farm_medals.GetValue() and not self.medal_rows:
            self.medals_unknown()
            return
        if self.farm_medals.GetValue() and not farm_medals:
            show_control(self.farm_medal_list)
            error(self, _("Tick the medals to farm with on the Medals page, or untick Change the medals for farming."))
            return
        here = {int(r["uid"]) for r in self.medal_rows if not r.get("missing")}
        if self.farm_medals.GetValue() and not any(int(r["uid"]) in here for r in farm_medals):
            show_control(self.farm_medal_list)
            error(self, _("None of the medals ticked to farm with is in the bag any more: tick others on the Medals "
                          "page."))
            return
        if self.farm_medals.GetValue() and self.medals_back.GetValue() and not usual_medals:
            show_control(self.usual_medal_list)
            error(self, _("Tick the usual medals on the Medals page, or untick Put the usual medals back on."))
            return
        p["farm_medals"] = self.farm_medals.GetValue()
        p["farm_medal_list"] = farm_medals
        p["medals_back"] = self.medals_back.GetValue()
        p["usual_medal_list"] = usual_medals
        p["farm_talents"] = self.farm_talents.GetValue()
        p["farm_talent_list"] = farm_talents
        p["talents_back"] = self.talents_back.GetValue()
        p["usual_talent_list"] = usual_talents
        try:
            save_pet_care(p, self.pet_care)
            save_team(p, self.team_ui)
        except ValueError as e:
            error(self, str(e))
            return
        if save_file(self, settings.save_profile, self.character, p):
            self.EndModal(wx.ID_OK)


class AdvancedDialog(Dialog):
    """Keys and fine tuning. Changes go into the profile dict; the character window saves it."""

    def __init__(self, parent: wx.Window, character: str, profile: dict[str, Any], game_folder: str = "") -> None:
        super().__init__(parent, title=_("Advanced settings - {name}", name=settings.profile_display(character)),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.p = profile
        self.game_folder = game_folder
        self.fighting_reset = False   # Reset the fighting settings was chosen (on_ok, ProfileDialog.show_fighting)
        self.keys = {k: get_key(profile, k) for k, _l in KEYS}
        self.opened_keys = {k: (v or "").strip().lower() for k, v in self.keys.items()}      # (to tell what was typed)
        self.opened_attack = [str(k).strip().lower() for k in profile["attack_keys"]]
        self.read_keys: dict[str, Any] = {}      # what "Read keys from the game" gave, in profile_keys' shape
        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)
        self.keys_page(nb)
        self.skills_page(nb)
        self.fighting_page(nb)
        self.health_page(nb)
        self.potions_page(nb)
        self.pets_page(nb)
        self.travel_page(nb)
        self.other_page(nb)
        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        ok_cancel(self, root)
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(620, 500))
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)

    def keys_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Keys"))
        self.key_list = labeled(panel, box, _("&Keys the bot presses:"),
                                lambda w: wx.ListCtrl(w, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=wx.Size(-1, 260)), 1)
        self.key_list.InsertColumn(0, _("Action"), width=260)
        self.key_list.InsertColumn(1, _("Key"), width=180)
        for i, (k, label) in enumerate(KEYS):
            self.key_list.InsertItem(i, _(label))
            self.key_list.SetItem(i, 1, self.keys[k] or _("none"))
        select_row(self.key_list, 0)
        buttons(panel, box, (opens(_("&Change key")), lambda e: self.change_key()),
                (_("&Read keys from the game"), self.on_read))
        # the keys and the menu every list has: Enter and a double click change the key
        self.key_gestures = ListGestures(self.key_list, [
            Act("edit", _("&Change key"), lambda: self.change_key(), opens=True),
            Act("", _("&Read keys from the game"), lambda: self.on_read(), needs_row=False),
        ], size=lambda: len(KEYS))
        f = Form(panel)
        self.attack_keys = f.text(_("&Attack keys when skills can't be read:"), " ".join(self.p["attack_keys"]))
        self.menu_keys_retry = f.check(
            _("When menus do nothing (chests, rides, dungeons, shops): wait a moment before choosing, and "
              "try once &more with the arrow keys and Enter"), self.p.get("menu_keys_retry", False))
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 10)

    def change_key(self) -> None:
        i = first_selected(self.key_list)
        if i < 0:
            return
        k, label = KEYS[i]
        with KeyDialog(self, _(label), self.keys[k], optional=k not in REQUIRED | ALWAYS_PRESSED) as d:
            if d.ShowModal() == wx.ID_OK:
                self.keys[k] = d.value
                self.key_list.SetItem(i, 1, d.value or _("none"))
        self.key_list.SetFocus()

    def on_read(self, _evt: wx.Event | None = None) -> None:
        binds = gamekeys.read(self.game_folder)
        if not binds:
            error(self, _("The game's key settings weren't found. Set the game folder in Settings first."))
            return
        got = gamekeys.profile_keys(binds)
        self.read_keys.update(got)
        move, turn = got.get("move_keys"), got.get("target_keys")
        for d in ("up", "down", "left", "right"):
            if isinstance(move, dict):
                self.keys["move." + d] = move[d] or ""
        for d in ("west", "north", "south", "east"):
            if isinstance(turn, dict):
                self.keys["target." + d] = turn[d] or ""
        for k, _l in KEYS:
            key = got.get(k)
            if isinstance(key, str):
                self.keys[k] = key
        for i, (k, _l) in enumerate(KEYS):
            self.key_list.SetItem(i, 1, self.keys[k] or _("none"))
        info(self, _("Keys read from the game."))

    def skills_page(self, nb: wx.Notebook) -> None:
        """Each skill on the keys (and each learned one) with the player's say over it."""
        p = self.p
        panel, box = page(nb, _("Skills"))
        f = Form(panel)
        self.smart = f.check(_("Choose &skills from what the game says about them (off: press the attack "
                               "keys in turn)"), p.get("smart_skills", True))
        box.Add(f.grid, 0, wx.EXPAND)
        self.skill_list = labeled(panel, box, _("S&kills:"),
                                  lambda w: wx.ListCtrl(w, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=wx.Size(-1, 200)), 1)
        for i, (title, width) in enumerate(((_("Skill"), 190), (_("Key"), 80), (_("Kind"), 150), (_("Use"), 170))):
            self.skill_list.InsertColumn(i, title, width=width)
        scanned: dict[str, Any] = p.get("scan") or {}
        info = {x["name"]: x for x in combat.knowledge().get(scanned.get("class") or "", [])}
        self.skill_info = info
        keys: dict[str, list[str]] = {}
        skill_keys: list[dict[str, Any]] = scanned.get("skill_keys", [])
        for x in skill_keys:
            if str(x["skill"]).isdigit():
                continue          # an empty key: the scan names it by its skill id, 0
            keys.setdefault(x["skill"], []).append(
                x["key"] if x.get("page", 1) == 1 else _("{key} (page {page})", key=x["key"], page=x["page"]))
        self.skill_rows = list(keys)
        learned: list[str] = scanned.get("skills", [])
        set_uses: dict[str, str] = p.get("skill_use") or {}
        for name in learned + sorted(set_uses):
            if name not in self.skill_rows:
                self.skill_rows.append(name)
        others: str = p.get("skill_use_others", "auto")
        self.uses = {n: set_uses.get(n) or others for n in self.skill_rows}
        for i, name in enumerate(self.skill_rows):
            role = info.get(name, {}).get("role")
            self.skill_list.InsertItem(i, name)
            self.skill_list.SetItem(i, 1, ", ".join(keys.get(name, [])) or _("none"))
            self.skill_list.SetItem(i, 2, _(ROLE_WORDS[role]) if role in ROLE_WORDS else "")
            self.skill_list.SetItem(i, 3, self.use_label(self.uses[name]))
        f = Form(panel)
        self.skill_use = f.choice(_("&Use the selected skill:"), [_(x) for x in USE_LABELS])
        self.skill_about = f.readonly(_("About the skill:"), lines=3)
        self.skill_others = f.choice(_("Skills not in this &list (learned or put on a key later):"),
                                     [_("The bot decides"), _("Never")], 1 if others == "never" else 0)
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 10)
        if not self.skill_rows:
            self.skill_about.ChangeValue(_("No skills yet: log in to this character and press Scan now in "
                                           "the character window."))
            self.skill_use.Enable(False)
        else:
            select_row(self.skill_list, 0)
            self.show_skill()
        self.skill_list.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda e: self.show_skill())
        self.skill_use.Bind(wx.EVT_CHOICE, lambda e: self.set_skill_use())

    @staticmethod
    def use_label(use: str) -> str:
        return _(USE_LABELS[combat.SKILL_USES.index(use)] if use in combat.SKILL_USES else USE_LABELS[0])

    def show_skill(self) -> None:
        i = first_selected(self.skill_list)
        if i < 0:
            return
        name = self.skill_rows[i]
        use = self.uses[name]
        self.skill_use.SetSelection(combat.SKILL_USES.index(use) if use in combat.SKILL_USES else 0)
        x = self.skill_info.get(name, {})
        bits: list[str] = []
        if x.get("role") in ROLE_WORDS:
            bits.append(_(ROLE_WORDS[x["role"]]).capitalize())
        if x.get("cd"):
            bits.append(_("cooldown {n} s", n="%g" % x["cd"]))
        if x.get("range"):
            bits.append(_("range {n}", n="%g" % x["range"]))
        text = ", ".join(bits)
        if x.get("text"):
            text = (text + ". " if text else "") + x["text"]
        self.skill_about.ChangeValue(text or _("The game's skill texts don't describe this one."))

    def set_skill_use(self) -> None:
        i = first_selected(self.skill_list)
        if i < 0:
            return
        use = combat.SKILL_USES[max(0, self.skill_use.GetSelection())]
        self.uses[self.skill_rows[i]] = use
        self.skill_list.SetItem(i, 3, self.use_label(use))

    def fighting_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Fighting"))
        f = group(panel, box, _("Fighting"))
        rng = p["attack_range"] if isinstance(p["attack_range"], (int, float)) else 0
        self.range_on, self.attack_range = f.optional(_("Set the attack &range myself"), bool(rng),
                                                      _("Range (tiles):"), rng or 3, 0.5, 30, decimal=True)
        self.attack_gap = f.decimal(_("&Pause between attack keys when skills can't be read, or none is ready "
                                      "(seconds):"), p["attack_gap"], 0.05, 5)
        self.pull = f.decimal(pull_label(p), p.get("pull_range", 0), 0, 15)
        self.fight_timeout = f.number(_("&Give up a fight after (seconds):"), p["fight_timeout"], 5, 600)
        self.no_damage = f.number(_("Give up when the enemy takes no &damage for (seconds):"),
                                  p["no_damage_timeout"], 3, 120)
        self.no_damage_casts = f.number(_("Or after this many casts that do &no damage:"),
                                        p.get("no_damage_casts", 3), 1, 20)
        self.press_burst = f.check(_("Press a skill again and &again until the game casts it"),
                                   p.get("press_burst", True))
        self.dodge_skills = f.check(_("Use Suppress and &Vengeance right after a dodge"),
                                    p.get("use_dodge_skills", False))
        self.plain_channels = f.check(_("Channel Pyroblast and &Blazing Storm without Blazing Combo (Elf)"),
                                      p.get("elf_plain_channels", False))
        self.chase = f.number(_("&Chase monsters up to this many steps away (patrol loops):"),
                              p.get("chase_range", 40), 5, 150)
        self.open_chests = f.check(_("&Open the chests that turn up while farming"), p.get("open_chests", True))
        self.chest_attacked, self.chest_attack_hp = f.optional(
            _("Open a chest next to me even when attac&ked"), p.get("chest_under_attack", False),
            _("Only above HP (%):"), p.get("chest_attack_hp", 70), 1, 100)
        hunt = p.get("chest_hunt_minutes", 5)
        self.hunt_on, self.hunt_minutes = f.optional(
            _("&Look for a chest the game announces on the map"), bool(hunt),
            _("Minutes to look for it:"), hunt or 5, 1, 30)
        no_kill = p.get("no_kill_minutes", 10)
        self.no_kill_on, self.no_kill = f.optional(
            _("&When nothing is killed for a while, try elsewhere, then stop"), bool(no_kill),
            _("Minutes without a kill:"), no_kill or 10, 3, 120)
        self.target_mode = f.choice(_("&Target keys pick:"), [_(n) for n in TARGET_MODE_LABELS],
                                    pick(list(range(len(settings.TARGET_MODES))), p.get("target_mode"), 0))
        self.zones_group(panel, box)
        f = group(panel, box, _("Walking"))
        self.stuck = f.number(_("Try every way out after this many &stuck walks in a row (stop only if none "
                                "works):"), p["stuck_limit"], 1, 50)
        reset = wx.Button(panel, label=_("Reset the &fighting settings to their defaults"))
        reset.Bind(wx.EVT_BUTTON, lambda e: self.on_reset_fighting())
        box.Add(reset, 0, wx.TOP, 10)

    def zones_group(self, panel: wx.Window, box: wx.Sizer) -> None:
        """The box for farming inside the danger zones (engine/zonefarm) and the two fusion power
        lines. Polson Wetland (engine/poisonmap) uses the lines too, with or without the box, so they
        are never greyed out. (The reset button leaves all three as they are.)"""
        p = self.p
        f = group(panel, box, _("Danger zones and Polson Wetland"))
        self.hazard_farm = f.check(
            _("Farm inside poison, lava and fire &zones when protected (farming uses your fight fusion beast, never "
              "a Swift; for Poison Swamp the Poison Immunity talent is enough; Walk to may then go into them "
              "too)"), p.get("hazard_farm", False))
        leave, back = zonefarm.own_lines(p)
        self.hazard_exit = f.number(_("Leave a zone when fusion power drops to (under 10, at your own risk):"),
                                    leave, zonefarm.EXIT_LEAST, zonefarm.EXIT_MOST)
        self.hazard_back = f.number(_("Go back into a zone when fusion power is back to:"), back,
                                    zonefarm.BACK_LEAST, zonefarm.BACK_MOST)

    def save_zones(self) -> None:
        """The danger zone choices into the profile (the lines also while unticked). A go back line
        under 10 above the leave line is raised, and said."""
        leave, back = self.hazard_exit.GetValue(), self.hazard_back.GetValue()
        if back < leave + zonefarm.LINES_APART:
            back = leave + zonefarm.LINES_APART
            info(self, _("Go back value raised to {n}: it must be at least 10 above the leave value", n=back))
        self.p["hazard_farm"] = self.hazard_farm.GetValue()
        self.p["hazard_exit_power"], self.p["hazard_back_power"] = leave, back

    def health_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Low HP"))
        f = group(panel, box, _("Between fights"))
        self.rest_below = f.number(_("&Rest before the next fight below HP (%):"), p.get("rest_below", 60), 1, 99)
        self.rest_until = f.number(_("Rest &until HP (%):"), p.get("rest_until", 90), 1, 100)
        f = group(panel, box, _("Skills"))
        self.defend_below = f.number(_("&Defensive skills below HP (%):"), p.get("defend_below", 40), 1, 99)
        self.emergency_below = f.number(_("&Shields and big heals below HP (%):"), p.get("emergency_below", 50), 1, 99)
        self.heal_below = f.number(_("&Heal skill below HP (%):"), p.get("heal_below", 85), 1, 100)
        self.heal_potion_below = f.number(_("With a heal skill, red &potions only below HP (%):"),
                                          p.get("heal_potion_below", 50), 1, 100)

    def travel_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Travel"))
        f = group(panel, box, _("Getting there"))
        # (the labels of the boxes a route depends on are named in travel.py: the walking window's route
        # notes quote them)
        self.prefer_walking = f.check(_(travel.WALK_FIRST_BOX), p.get("prefer_walking", False))
        self.use_transport = f.check(_(travel.CABLE_CARS_BOX), p.get("use_transport", True))
        self.use_airships = f.check(_(travel.AIRSHIPS_BOX), p.get("use_airships", True))
        self.vip = f.check(_("I'm a &VIP (cable cars and airships are free)"), p.get("vip", False))
        self.save_fares = f.check(_(travel.SAVE_FARES_BOX), p.get("save_fares", False))
        # (the bot quotes this text when a stuck walk is kept from the hearthstone: travel.STONES_BOX)
        self.travel_items = f.check(_(travel.STONES_BOX), p.get("use_travel_items", False))
        self.teleport_skills = f.check(_(travel.SKILLS_BOX), p.get("use_teleport_skills", True))
        self.remember_exits = f.check(_(travel.REMEMBER_EXITS_BOX), p.get("remember_exits", False))
        f = group(panel, box, _("Ending a run"))
        self.end_safe = f.check(_("&End on a map without monsters when the run began in a dungeon, at an unread "
                                  "place or where monsters spawn (off: stay where it stops)"), p.get("end_safe", True))

    def potions_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Potions"))
        self.potion_ui: dict[str, PotionTiming] = {}
        for kind, title in (("hp", _("HP")), ("mp", _("MP"))):
            self.potion_ui[kind] = potion_timing(group(panel, box, title), p, kind)

    def pets_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Pets"))
        self.pet_care = pet_care(panel, box, self.p)

    def other_page(self, nb: wx.Notebook) -> None:
        p = self.p
        panel, box = page(nb, _("Other"))
        f = group(panel, box, _("Going home"))
        self.hearth_item = f.text(_("&Hearthstone item:"), p["hearthstone_item"])
        f = group(panel, box, _("Reading the game"))
        self.sheet_every = f.number(_("When the agent can't read the character sheet, open it every (seconds):"),
                                    p["sheet_every"], 10, 3600)
        self.drop_tail = f.number(_("Drop time used after reaching safety (seconds):"),
                                  p.get("drop_tail_seconds", 300), 0, 1800)
        self.close_popups = f.check(_("&Close windows the game opens by itself"), p.get("close_popups", True))
        self.points_every = f.decimal(_("Read rage, marks or combos in fights every (seconds):"),
                                      p.get("points_every", 1.5), 0.5, 30)
        self.mp_every = f.number(_("When the agent can't ask for HP and MP, read MP near the potion mark every "
                                   "(seconds):"), p.get("mp_check_every", 10), 2, 120)
        f = group(panel, box, _("Bag"))
        self.only_this_run = f.check(_("Items with no rule: touch &only what this run picked up"),
                                     p.get("only_this_run", False))
        self.restock_every = f.number(_("Check the bag for restocking every (seconds):"),
                                      p.get("restock_check_every", 30), 5, 600)

    def on_reset_fighting(self) -> None:
        """A profile kept from older versions keeps the fighting values they saved, and a player
        whose fights had gone slow deleted the whole profile to get them back. This puts the fighting
        settings back to the defaults - the pause between keys, the times and casts to give up, the
        skill pressing, range, chase and target keys, the skills' uses, the fight readings, and the
        character window's fighting boxes - and nothing else: keys, bag, supplies, triggers, team.
        Kept only on Save."""
        if not ask(self, _("Put the fighting settings back to their defaults? The pause between attack keys, "
                           "the times and casts to give up a fight, the skill pressing, the attack range, the "
                           "chase, the Target keys pick choice, each skill's use, the fight readings, and the "
                           "fighting boxes of the character window. Your keys, bag, supplies and everything else "
                           "stay as they are. Nothing is kept until you save."), _("Reset the fighting settings")):
            return
        d = settings.PROFILE_DEFAULTS
        self.range_on.SetValue(False)
        self.attack_range.Enable(False)
        enable_label(self.attack_range, False)
        self.attack_gap.SetValue("%g" % d["attack_gap"])
        self.pull.SetValue("%g" % d["pull_range"])
        self.fight_timeout.SetValue(int(d["fight_timeout"]))
        self.no_damage.SetValue(int(d["no_damage_timeout"]))
        self.no_damage_casts.SetValue(int(d["no_damage_casts"]))
        self.press_burst.SetValue(bool(d["press_burst"]))
        self.dodge_skills.SetValue(bool(d["use_dodge_skills"]))
        self.plain_channels.SetValue(bool(d["elf_plain_channels"]))
        self.chase.SetValue(int(d["chase_range"]))
        self.target_mode.SetSelection(int(d["target_mode"]))
        self.smart.SetValue(bool(d["smart_skills"]))
        self.skill_others.SetSelection(0)
        self.uses = {name: "auto" for name in self.skill_rows}
        for i in range(len(self.skill_rows)):
            self.skill_list.SetItem(i, 3, self.use_label("auto"))
        self.show_skill()
        self.points_every.SetValue("%g" % d["points_every"])
        self.mp_every.SetValue(int(d["mp_check_every"]))
        self.fighting_reset = True
        info(self, _("The fighting settings are back to their defaults. Save to keep them."))

    def note_typed_keys(self) -> None:
        """Remember in the profile which key settings the player typed, so that a scan leaves them (the
        game's keymap fills the others). A setting changed here and not the game's own key is typed; one
        that now is the game's key (the last scan's, or Read keys from the game's) follows the game
        again; one not touched keeps what it was."""
        p = self.p
        seen: dict[str, Any] = p.get("scan") or {}
        game: dict[str, Any] = {**(seen.get("keys") or {}), **self.read_keys}
        typed = scan.hand_keys(p)
        changed = {key_setting(k) for k, _l in KEYS if (self.keys[k] or "").strip().lower() != self.opened_keys[k]}
        for setting in {key_setting(k) for k, _l in KEYS}:
            if setting in game and p.get(setting) == game[setting]:
                typed.discard(setting)
            elif setting in changed:
                typed.add(setting)
        first_page = scan.first_page_keys(p.get("scan") or {})
        if first_page and p["attack_keys"] == first_page:
            typed.discard("attack_keys")
        elif p["attack_keys"] != self.opened_attack:
            typed.add("attack_keys")
        p["keys_by_hand"] = sorted(typed)

    def on_ok(self, _evt: wx.Event) -> None:
        refilled: list[str] = []
        for k, label in KEYS:
            if k in ALWAYS_PRESSED and not (self.keys[k] or "").strip():
                self.keys[k] = settings.PROFILE_DEFAULTS[k]      # the bot never presses an empty key
                refilled.append(_("{action}: '{value}'", action=_(label), value=self.keys[k]))
        if refilled:
            info(self, _("These keys were empty and are back to their defaults:\n{items}", items="\n".join(refilled)))
        for k, label in KEYS:
            v = (self.keys[k] or "").strip().lower()
            if (k in REQUIRED or k in ALWAYS_PRESSED or v not in ("", "auto")) and not key_ok(v):
                show_control(self.key_list)
                select_row(self.key_list, [name for name, _label in KEYS].index(k))
                error(self, _("{action}: '{value}' isn't a key the bot can press.", action=_(label), value=v))
                return
        attack = self.attack_keys.GetValue().split()
        if not attack or not all(key_ok(k) for k in attack):
            show_control(self.attack_keys)
            error(self, _("Attack keys: enter keys separated by spaces, for example: j y . h"))
            return
        if not self.keys["hearthstone_key"].strip() and not self.hearth_item.GetValue().strip():
            show_control(self.hearth_item)
            error(self, _("Enter the hearthstone item's name, or give it a hotkey."))
            return
        try:
            gap = read_decimal(self.attack_gap)
            pull = read_decimal(self.pull)
            rng = read_decimal(self.attack_range) if self.range_on.GetValue() else None
            cool = {k: read_decimal(ui["gap"]) if ui["gap_on"].GetValue() else None
                    for k, ui in self.potion_ui.items()}
            points_every = read_decimal(self.points_every)
            save_pet_care(self.p, self.pet_care)
        except ValueError as e:
            error(self, str(e))
            return
        p = self.p
        for k, _l in KEYS:
            set_key(p, k, (self.keys[k] or "").strip().lower())
        p["attack_keys"] = [k.lower() for k in attack]
        self.note_typed_keys()
        p["menu_keys_retry"] = self.menu_keys_retry.GetValue()
        p["attack_gap"] = gap
        p["attack_range"] = rng if rng else "auto"
        p["pull_range"] = pull
        p["fight_timeout"] = self.fight_timeout.GetValue()
        p["no_damage_timeout"] = self.no_damage.GetValue()
        p["no_damage_casts"] = self.no_damage_casts.GetValue()
        p["press_burst"] = self.press_burst.GetValue()
        p["use_dodge_skills"] = self.dodge_skills.GetValue()
        p["elf_plain_channels"] = self.plain_channels.GetValue()
        p["chase_range"] = self.chase.GetValue()
        p["open_chests"] = self.open_chests.GetValue()
        p["chest_under_attack"] = self.chest_attacked.GetValue()
        p["chest_attack_hp"] = self.chest_attack_hp.GetValue()
        p["no_kill_minutes"] = self.no_kill.GetValue() if self.no_kill_on.GetValue() else 0
        p["chest_hunt_minutes"] = self.hunt_minutes.GetValue() if self.hunt_on.GetValue() else 0
        p["smart_skills"] = self.smart.GetValue()
        others = "never" if self.skill_others.GetSelection() == 1 else "auto"
        p["skill_use_others"] = others
        # only what differs from the "not in this list" choice: a skill left there follows it
        p["skill_use"] = {n: u for n, u in self.uses.items() if u != others}
        p["rest_below"] = self.rest_below.GetValue()
        p["rest_until"] = self.rest_until.GetValue()
        p["defend_below"] = self.defend_below.GetValue()
        p["emergency_below"] = self.emergency_below.GetValue()
        p["heal_below"] = self.heal_below.GetValue()
        p["heal_potion_below"] = self.heal_potion_below.GetValue()
        p["prefer_walking"] = self.prefer_walking.GetValue()
        p["use_transport"] = self.use_transport.GetValue()
        p["use_airships"] = self.use_airships.GetValue()
        p["vip"] = self.vip.GetValue()
        p["save_fares"] = self.save_fares.GetValue()
        p["use_travel_items"] = self.travel_items.GetValue()
        p["use_teleport_skills"] = self.teleport_skills.GetValue()
        p["remember_exits"] = self.remember_exits.GetValue()
        p["end_safe"] = self.end_safe.GetValue()
        p["points_every"] = points_every
        p["mp_check_every"] = self.mp_every.GetValue()
        p["only_this_run"] = self.only_this_run.GetValue()
        p["restock_check_every"] = self.restock_every.GetValue()
        p["target_mode"] = self.target_mode.GetSelection()
        p["stuck_limit"] = self.stuck.GetValue()
        for kind, ui in self.potion_ui.items():
            p[kind + "_below"] = ui["below"].GetValue() if ui["below_on"].GetValue() else "auto"
            p[kind + "_cooldown"] = cool[kind] if cool[kind] is not None else "auto"
        p["hearthstone_item"] = self.hearth_item.GetValue().strip()
        p["sheet_every"] = self.sheet_every.GetValue()
        p["drop_tail_seconds"] = self.drop_tail.GetValue()
        p["close_popups"] = self.close_popups.GetValue()
        self.save_zones()
        if self.fighting_reset:
            for key in MAIN_FIGHTING:      # the character window's own boxes (it shows them again)
                p[key] = copy.deepcopy(settings.PROFILE_DEFAULTS[key])
        self.EndModal(wx.ID_OK)
