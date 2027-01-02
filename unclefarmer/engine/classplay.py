"""How each class plays: one profile per class, so the fight code asks the class instead of
naming it.

A profile holds what the skill texts alone can't say:
  style          "melee" or "ranged": how close the class fights.
  follows        "auto" attack style walks us in with the game's follow attack (Warrior, Orc).
                 The Assassin walks up itself: its first hit is Kidney Strike or Leap Gouge's
                 teleport, not the base attack pressed all the way in.
  resource       what the T key reads for it ("rage", "marks", "combos", "elements", "spikes"), or None.
  uses           the bot's own rule for some of its skills (below). A skill a profile doesn't
                 name, or names AUTO, goes by the general rules of combat.py.
  sounds         skills the game casts without any cast report (IN op=41): the sound it plays
                 for them when they go off is the only sign (the agent's `sounds`). Measured in
                 game, one skill at a time, on a quiet map.
  placed         those of sounds that land somewhere (Blizzard): their sound may be played there,
                 so it is taken wherever it comes from while our own press waits for it. The others'
                 are ours only when played at no place (another player's is played where they stand).
  unheard        skills the game may cast without a cast report, when their sound can't be heard
                 (or none is measured): pressed once, never in a burst that waits for a report, and
                 taken as cast, so that their cooldown runs from the press (SkillBook.unheard).
  wants_on_keys  (skill, [skills that make it worth a key]): named once when learned but on
                 no key, as the class's heals and buffs are.
  flight         (skill, when) raised while we walk off from a boss (engine/bossflight), when on
                 a key and ready. AT_ONCE as soon as the walk starts; HELD when something holds us
                 where we stand; STRUCK_SHIELD once the boss strikes us or a debuff lands; JUMP a
                 jump backward from a boss we select; HIDE once well away: stop, and do nothing
                 until it ends. A skill the player set to Never stays out.
  combos         its talent rules (combos.py says what each kind means).
  module         its combos' own logic, when rules can't say it all (the Elf's fire chain): made
                 by the combo engine for a book of that class, and called at fixed points.
  play           the class's own fight order, when it has one (the Assassin's critical window:
                 assassin.Play, with its Leap Gouge and Shadow Steps to a monster and the combos
                 kept and spent), made for a book of that class.
  concentrated   what to attack with while a talent makes the damage stronger for a few seconds
                 (combos: concentrate), asked after the class's own order and before the general
                 choice (the Witcher's Spiritual Concentration: witcher.concentrated_pick).
  ice            the Mage's ice (mage.MageIce: what its freezes hold still, Frost Nova to make
                 room, its spikes, its shield, the arrow it opens with), made for a book of that
                 class, combos on or off.
  fire           the Elf's free channel (elf_combos.ElfFire: which of combo_channels a freed one
                 is, how it is pressed and kept, Ignition before it), made for a book of that
                 class, combos on or off.
  hunt           the Hunter's marks, traps and Escape (hunter.Hunt: when a mark is sure, the shots
                 it allows and what they reach, a trap at our feet, the jump backward that kites,
                 gets out of a bad moment or goes ahead on a walk), made for a book of that class,
                 combos on or off.
  steady_shields shields whose text says damage doesn't interrupt a cast while they are up (the
                 Elf's Magic Shield): counted on only once seen cast, for their time. The Mage's Ice
                 Shield is its ice's (used up by the damage it takes).
  reported_dispels  the class's dispels the game was measured to send a cast report for: one pressed
                 and never reported never went (SkillBook.dispel_now).
  spare_inside   every_fight skills that in a dungeon wait for a hard fight, as the general rule has
                 them: their long cooldown is kept for the bosses (Winter Horn).
  free_heals     skills whose form lets the heals cost no magic for as long as their text says (the
                 Priest's Soul of Redemption): a heal the MP can't pay for is still pressed then.
  talent_names   {the name a talent's text calls a skill by: its name in the skill list}, where the two
                 differ (the Priest's Mind Whip is "Divine Whip" there).
  combo_channels channels a combo of the class can free of their channel (the Elf's Blazing Combo
                 for Pyroblast and Blazing Storm): no check of the monsters' swings, no press burst,
                 ready and pressed past their range once freed - combos on or off, as before.
  mark_shots     skills that hit every marked target and take the marks away (the Hunter's Marked
                 Shot and Burst Shot): worth a press only for marks the game showed after the last
                 monster died, and weighed by how many there are (hunt).
  combo_least    skills whose text gives a range of combos ("cost 0-20 combos"): the fewest the game
                 takes them with (tried in game), instead of skills.json's most (the Assassin's Blade
                 Fury Dance went with 14 of its 20); play reads it (assassin.Play.least, as_spent).

A rule here is the bot's own choice: it applies only while the player leaves the skill to the
bot ("auto" in the profile's skill list). Never, emergency-only and whenever-ready win.

Rules (each skill gets at most one):
  every_fight      pressed in every fight whenever it is ready and not still on us.
  struck           pressed in a fight once a monster is striking at us.
  struck_hurt      the same, but only under `below` % HP, or with `pack` monsters striking once HP is
                   under PACK_HURT % (a pack whose blows do nothing is no reason: 29-33 a hit on an
                   Elf's 186,000 HP sent Magic Shield up 4 times in a night).
  last_resort      pressed in a fight only under `below` % HP (a guard that stops us fighting).
A skill outside the global cooldown (Scorch, Concentrated Will) is pressed while that cooldown runs,
so it never takes an attack's place; the others between two attacks.
  struck_near      pressed in a fight under `below` % HP once a monster striking at us (or our pet)
                   stands within the skill's own range of us: a trap put down at our feet.
  long_fight_only  an attack kept for a long fight (a target with LONG_FIGHT_HP times our HP).
  pack_only        an area attack pressed only when it would hit two monsters or more, or on a long
                   fight: on one monster it costs far more (mana, a Warrior's rage) than a
                   single-target attack for no more damage.
  never_farm       never pressed while farming (it pushes the monster away, or does nothing alone).
  target_dodged    a strike the game takes only after the target dodged our last attack (Suppress), and
  we_dodged        one it takes only after we dodged an attack (Vengeance): pressed right after that
                   dodge (engine/dodges.py). Only for a player who ticks it (use_dodge_skills); without
                   the tick these rules change nothing, and they apply to "Whenever it's ready" too.

Some are acted on by a class's own object only, and a profile without it is refused: struck_near
and mark_shots need hunt, combo_least play, a concentrate combo concentrated, a release combo and
combo_channels fire.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import dodges, witcher
from .assassin import Play as AssassinPlay
from .elf_combos import BLAZING_STORM, CHANNEL_SKILLS, ELF_RULES, IGNITION, PYROBLAST, ElfChain, ElfFire
from .hunter import Hunt
from .mage import MAGE_RULES, MageIce

Rule = dict[str, Any]


@dataclass(frozen=True)
class Use:
    """The bot's rule for one skill (see the module's text)."""

    kind: str
    below: int = 0        # struck_hurt: under this % HP...
    pack: int = 0         # ... or with this many monsters striking at us


AT_ONCE, HELD, STRUCK_SHIELD, JUMP, HIDE = "at_once", "held", "struck", "jump", "hide"    # (flight)
FLIGHT_KINDS = (AT_ONCE, HELD, STRUCK_SHIELD, JUMP, HIDE)

AUTO = Use("auto")
EVERY_FIGHT = Use("every_fight")
STRUCK = Use("struck")
LONG_FIGHT_ONLY = Use("long_fight_only")
PACK_ONLY = Use("pack_only")
NEVER_FARM = Use("never_farm")
TARGET_DODGED = Use(dodges.TARGET)
WE_DODGED = Use(dodges.OURS)
PACK_HITS = 2           # pack_only: the monsters an area attack must be about to hit
PACK_HURT = 90           # struck_hurt: % HP under which its pack of strikers counts


def struck_hurt(below: int, pack: int) -> Use:
    return Use("struck_hurt", below=below, pack=pack)


def struck_near(below: int) -> Use:
    return Use("struck_near", below=below)


def last_resort(below: int) -> Use:
    return Use("last_resort", below=below)


USE_KINDS = ("auto", "every_fight", "struck", "struck_hurt", "struck_near", "last_resort", "long_fight_only",
             "pack_only", "never_farm", *dodges.KINDS)
# rules pressed on their own, for us (SkillBook.class_press), the most urgent first when several are due
# (Magic Shield's struck_hurt before Lava Armor's struck), and those that shape the attack choice
PRESSED = ("last_resort", "struck_hurt", "struck_near", "struck", "every_fight")
RESOURCES = ("rage", "marks", "combos", "elements", "spikes")


@dataclass(frozen=True)
class ClassPlay:
    name: str
    style: str
    follows: bool = False
    resource: str | None = None
    uses: Mapping[str, Use] = field(default_factory=dict[str, Use])
    sounds: Mapping[str, int] = field(default_factory=dict[str, int])
    placed: tuple[str, ...] = ()
    wants_on_keys: tuple[tuple[str, tuple[str, ...]], ...] = ()
    combos: tuple[Rule, ...] = ()
    module: type[ElfChain] | None = None
    combo_channels: tuple[str, ...] = ()
    play: type[AssassinPlay] | None = None
    mark_shots: tuple[str, ...] = ()
    combo_least: Mapping[str, int] = field(default_factory=dict[str, int])
    flight: tuple[tuple[str, str], ...] = ()
    ice: type[MageIce] | None = None
    fire: type[ElfFire] | None = None
    hunt: type[Hunt] | None = None
    unheard: tuple[str, ...] = ()
    steady_shields: tuple[str, ...] = ()
    reported_dispels: tuple[str, ...] = ()
    spare_inside: tuple[str, ...] = ()
    free_heals: tuple[str, ...] = ()
    talent_names: Mapping[str, str] = field(default_factory=dict[str, str])
    concentrated: Callable[[Any, Any], dict[str, Any] | None] | None = None    # (the combos, the pick's view)

    def __post_init__(self) -> None:
        """A rule or field only the class's own object acts on would do nothing without it, and
        without a word (a struck_near trap never put down): such a profile is refused as it is made."""
        needs: tuple[tuple[str, bool, str, object], ...] = (
            ("a struck_near rule", any(u.kind == "struck_near" for u in self.uses.values()), "hunt", self.hunt),
            ("mark_shots", bool(self.mark_shots), "hunt", self.hunt),
            ("combo_least", bool(self.combo_least), "play", self.play),
            ("a concentrate combo", any("concentrate" in r for r in self.combos), "concentrated", self.concentrated),
            ("a release combo", bool(self.releases), "fire", self.fire),
            ("combo_channels", bool(self.combo_channels), "fire", self.fire),
        )
        for what, used, name, given in needs:
            if used and given is None:
                raise ValueError("%s: %s does nothing without %s=" % (self.name, what, name))

    def use(self, skill: str) -> Use:
        return self.uses.get(skill, AUTO)

    @property
    def releases(self) -> tuple[str, ...]:
        """Skills of its combos that spend what others built (Ignition): pressed just before the
        attack they go with, outside the global cooldown, never picked on their own."""
        return tuple(r["release"][0] for r in self.combos if "release" in r)


ELF = ClassPlay(
    "Elf", "ranged", resource="elements",
    uses={
        # attacks: the general picker and the fire combos (elf_combos.py) choose between them
        "Fireball": AUTO,              # base attack
        "Fire Impact": AUTO,           # always crits; Flame Combo and Blazing Combo prime it
        "Fire Surge": AUTO,            # its cone counts once per monster it hits
        "Sear": AUTO,                  # a debuff for long fights (the general rule)
        "Pyroblast": AUTO,             # a channel, instant once Blazing Combo allows it
        "Blazing Storm": AUTO,         # the same for a pack
        IGNITION: AUTO,                # spends all 5 fire elements on the planned channel
        "Magma": AUTO,                 # control: never chosen to attack (combat.py)
        "Dragon's Breath": AUTO,       # control: the same
        # for ourselves
        "Scorch": EVERY_FIGHT,         # +50% critical hit for 10 s, outside the global cooldown: costs no attack
        "Critical Blaze": EVERY_FIGHT,  # +50% magic critical hit for 30 s; only hard fights before
        "Lava Armor": STRUCK,          # +15% critical hit and -30% physical damage for 10 s
        "Magic Shield": struck_hurt(70, 3),  # absorbs all damage 10 s; 1 minute cooldown
        "Elven Ascension": NEVER_FARM,  # removes a stun: nothing tells the bot it is stunned yet
        "Purification": AUTO,          # our dispel (dispel_now)
        "Invisibility": NEVER_FARM,    # any action ends it: no use while farming
        "Elven Teleportation": AUTO,   # teleports are never pressed in a fight
        "Elven Teleportation Portal": AUTO,
    },
    # Measured 2026-12-08 (one press each, Underwater World): no cast report, the game plays this sound.
    # Ignition measured 2026-12-09 (3 fire elements, page 2): no cast report either, 12677 at no place.
    sounds={"Scorch": 12675, "Lava Armor": 12674, "Magic Shield": 12678, IGNITION: 12677},
    steady_shields=("Magic Shield",),
    reported_dispels=("Purification",),           # (309 reports in the field logs, spelled "Purifiscation")
    wants_on_keys=((IGNITION, (PYROBLAST, BLAZING_STORM)),),
    combos=ELF_RULES,
    module=ElfChain,
    fire=ElfFire,
    combo_channels=CHANNEL_SKILLS,
    flight=(("Magic Shield", AT_ONCE), ("Invisibility", HIDE)),     # (hidden, the boss loses us)
)

PRIEST = ClassPlay(
    "Priest", "ranged",
    # Measured 2026-12-08 (one press each, `slot n` as the bot does): no cast report, the game plays this.
    sounds={"Concentrated Will": 12806, "Divine Protection": 12841, "Soul of Redemption": 12842},
    uses={
        # attacks
        "Retribution": AUTO,           # base attack: ~80% of a night's damage
        "Holy Light Wave": AUTO,       # its arc counts once per monster it hits
        "Divine Nova": AUTO,           # Wisdom ends its cooldown on any critical hit
        # a 3 s channel any hit breaks, and a burn the monster dies before: 8 of 10 casts hit nothing
        "Divine Fire": LONG_FIGHT_ONLY,
        # its damage comes over 15 s, mostly after the monster is dead (Divine Whip still keeps it up)
        "Mind Whip": LONG_FIGHT_ONLY,
        # pushes the monster 18 yards away: we would walk after it
        "Spiral Blast": NEVER_FARM,
        # heals: Heal is the quick heal (heal_now), the big ones are for a bad moment (emergency)
        "Heal": AUTO,
        "Recover": AUTO,
        "Healing Prayers": AUTO,
        "Light of Miracles": AUTO,
        "Divine Anthem": AUTO,
        "Resurrection": AUTO,          # needs a dead teammate: never pressed farming alone
        # for ourselves
        "Requiem": AUTO,               # a 2-minute buff, kept up all the time (buff_now)
        "Holy Light": AUTO,            # our dispel (dispel_now)
        "Group Dispel": AUTO,
        # -20% damage for 15 s, outside the global cooldown (costs no attack), 40 s cooldown: a fight's
        # monster dies in ~3.5 s, so it goes up at the first strike, not once HP is already down
        "Concentrated Will": STRUCK,
        "Divine Protection": NEVER_FARM,   # removes a root: nothing tells the bot it is rooted yet
        "Soul of Redemption": last_resort(25),   # cannot move or attack for 10 s: the very last thing
    },
    combos=(
        {"talent": None, "reset": ("Divine Nova", "Divine Fire")},
        {"talent": "Wisdom", "reset": ("*", "Divine Nova")},
        {"talent": "Divine Whip", "keep": "Mind Whip", "lasts": 15.0},
        {"talent": "Divine Whip", "while_on": ("Divine Nova", "Mind Whip"), "lasts": 15.0},
    ),
    flight=(("Concentrated Will", AT_ONCE), ("Divine Protection", HELD)),
    reported_dispels=("Holy Light", "Group Dispel"),       # measured 2026-12-08
    free_heals=("Soul of Redemption",),           # "without costing mana", for its 10 s
    talent_names={"Divine Whip": "Mind Whip"},    # the Priest's only whip; the talent's own text calls it this
)

WITCHER = ClassPlay(        # the game's Sorceress (study: reponses 2026-12-08-etude-sorciere)
    "Witcher", "ranged", concentrated=witcher.concentrated_pick,
    uses={
        # attacks: the general picker (an area skill counts once per monster it would hit, and only
        # when the target is within its own range: 10 and 12 yards against Shadow Arrow's 20)
        "Shadow Arrow": AUTO,          # base attack: 85-90% of a night's damage
        "Skeleton Explosion": AUTO,
        "Dead Toxin": AUTO,
        # damage over 15 s (and toughness down): ~4,400 counted a cast against ~16,000 for a Shadow
        # Arrow, the monster dead in 3.3 s; Enhanced Explosion's "keep" still puts it on every target
        "Corrosion Spell": LONG_FIGHT_ONLY,
        "Incessant Pain": LONG_FIGHT_ONLY,   # damage over 8 s, stacking: the same
        # control
        "Undead Grip": NEVER_FARM,     # a slowed monster takes longer to come to us
        # roots and -50% critical hit resist: a long fight's debuff, but cast with no target around us like
        # the skills the game sends no report for, and its sound isn't measured yet: a silent one would lose
        # a 1.2 s burst every few seconds of a boss fight. Not while farming until it is measured.
        "Undead Ensnare": NEVER_FARM,
        # for ourselves
        "Summon Spirit": STRUCK,       # -30% damage 15 s, outside the global cooldown (costs no attack)
        "Undying Resolve": struck_hurt(70, 3),   # -40% damage 8 s, 30 s cooldown: as the Elf's Magic Shield
        "Break the Chain": NEVER_FARM,   # removes a knock-out: nothing tells the bot it is knocked out yet
        "Soul Purify": AUTO,           # our dispel (dispel_now)
        "Spiritual Totem": AUTO,       # +100% magic accuracy 30 s: totems are no buff for the bot, never pressed (Shadow Arrow hardly misses)
        # heals: Healing Wave is the quick heal (heal_now), the totems are for a bad moment (emergency)
        "Healing Wave": AUTO,
        "Healing Surge": AUTO,         # a 1.5 s channel any hit breaks: never chosen alone
        "Healing Chain": AUTO,         # jumps between party members: never chosen alone
        "Healing Fountain Totem": AUTO,
        "Healing Tide Totem": AUTO,
        "Soul Returnal": AUTO,         # needs a dead teammate: never pressed farming alone
    },
    # Measured 2026-12-08 (a level 89 Sorceress, `slot n` as the bot does, a busy map): no cast report, the
    # game plays this at no place (0, 0) ~0.17 s after the press; the defences play a second one too (12862,
    # 12869, 12870), the first is the skill's own. Undead Grip and Undead Ensnare were refused with no enemy
    # near (sound 1023): theirs is still to measure.
    sounds={"Summon Spirit": 12988, "Undying Resolve": 12992, "Break the Chain": 12991,
            "Healing Fountain Totem": 12973, "Healing Tide Totem": 12979, "Spiritual Totem": 12994},
    combos=(
        {"talent": "Enhanced Explosion", "keep": "Corrosion Spell"},
        {"talent": "Enhanced Explosion", "while_on": ("Skeleton Explosion", "Corrosion Spell"), "lasts": 15.0},
        {"talent": "Dead Toxin Surge", "reset": ("Shadow Arrow", "Dead Toxin")},
        # +30% spell damage for 4 s after a critical direct hit
        {"talent": "Spiritual Concentration", "concentrate": 4.0},
    ),
    flight=(("Undying Resolve", AT_ONCE),),
    reported_dispels=("Soul Purify",),                      # measured 2026-12-08
)

HUNTER = ClassPlay(         # study: reponses 2026-12-09-etude-hunter (7 nights of a level 100 Hunter, game tests)
    "Hunter", "ranged", resource="marks",
    uses={
        # attacks: Arcane Shot ~44% of a night's damage, Aimed Shot ~30%
        "Arcane Shot": AUTO,           # base attack
        "Aimed Shot": AUTO,
        # area attacks that cost 3,000 and 5,000 mana: on one monster (76% and 83% of their casts) Multi
        # Shot hit as hard as Arcane Shot (400 mana) and Rapid Arrows less than Aimed Shot (280)
        "Multi Shot": PACK_ONLY,
        "Rapid Arrows": PACK_ONLY,
        # hit every marked target (mark_shots): only on marks shown after the last monster died, by how many
        "Marked Shot": AUTO,
        "Burst Shot": AUTO,
        # control
        "Concussive Shot": NEVER_FARM,     # stuns beasts only, and costs an attack's global cooldown
        "Throw Hunting Net": NEVER_FARM,   # a slowed monster takes longer to come to us
        "Tar Trap": NEVER_FARM,            # slows the first 3 that come: the same
        # the first monster to come near can't strike for 6 s; put down at our feet (seen in game), so
        # only once one striking at us stands within its 3 yards, and we are hurt
        "Vine Trap": struck_near(80),
        # for ourselves
        "Bull's Eye": AUTO,            # +100 accuracy 10 s: a hard fight's buff; hardly a miss in a night
        "Turtle Guardian": AUTO,       # -30% damage 8 s but no attacks: the general emergency under 30% HP
        "Escape": AUTO,                # a jump away from the target, only with one selected (seen in game)
        "Strong-Arm Aura": AUTO,       # 2-minute party buffs, kept up all the time
        "Tranquility Aura": AUTO,
        # debuffs for a long fight (one cooldown for the three)
        "Viper Sting": AUTO,
        "Adder Sting": AUTO,
        "Scorpion Sting": AUTO,
    },
    # Measured 2026-12-09 (a Hunter in Margit Rainforest, one press each): no cast report, the game plays this
    # at no place ~0.17 s after the press; a trap then shows as our own entity at our feet. Escape, the net and
    # the attacks have cast reports.
    sounds={"Vine Trap": 12277, "Tar Trap": 12275, "Bull's Eye": 12268, "Turtle Guardian": 12279},
    combos=(
        {"talent": "Call of the Wilderness", "reset": ("Arcane Shot", "Rapid Arrows")},
        {"talent": "Steady Hands", "before": ("Aimed Shot", ("Rapid Arrows", "Burst Shot", "Marked Shot"))},
    ),
    mark_shots=("Marked Shot", "Burst Shot"),
    hunt=Hunt,
    flight=(("Escape", JUMP),),
)

ASSASSIN = ClassPlay(       # studies: reponses 2026-12-09-etude-assassin-theorie, 2026-12-10 night of measures (level 89)
    "Assassin", "melee", resource="combos", play=AssassinPlay,
    uses={
        # attacks: the Assassin's own order (assassin.Play) first, then the general picker
        "Blade Strike": AUTO,          # base attack
        "Rapid Sting": AUTO,           # 0-8 combos: from 3 (combo_least), as hard as with 8 or nearly
        "Relentless Slash": AUTO,      # 8 combos, back on a critical hit
        "Kidney Strike": AUTO,         # the critical window, opened by the Assassin's order
        "Leap Gouge": AUTO,            # the same window from 15-20 yards (leap_for)
        # 3 targets, 4,000 mana: on one monster (142 of a night's 161 casts) it hit 20% harder than Blade
        # Strike for ten times the mana
        "Fan of Knives": PACK_ONLY,
        "Blade Fury Dance": AUTO,      # 5 targets round us: the Assassin's order keeps it for 3 monsters
        "Puncture": AUTO,              # long fights (the Assassin's order)
        "Slit Throat": AUTO,           # long fights (the Assassin's order)
        "Sap": NEVER_FARM,             # knocks out the monster we hit: nothing to gain alone
        "Shattering Moon": AUTO,       # anti-heal: never pressed while farming (its role)
        "Poison Blade": AUTO,          # the same
        "Scorn": AUTO,                 # taunts: never pressed while farming (their role)
        "Dark Quake": AUTO,
        # for ourselves
        "Piercing Shriek": AUTO,       # +50% critical hit 2 minutes, kept up (combos saved for it)
        "Void Shift": NEVER_FARM,      # +50% dodge for the same 20 combos: it took Shriek's combos
        "Shadow Steps": AUTO,          # +50% speed: long walks, a monster far off
        "Shadow Cloak": AUTO,          # -50% MAGIC damage: an emergency shield after the others
    },
    # Measured 2026-12-09/10 (a level 89 Assassin, spectre wilderness): no cast report, the game plays this at no
    # place ~0.17 s after the press (Shadow Steps: 28 of its 29 speed-ups; Shadow Cloak: one press). The
    # attacks, Kidney Strike, Leap Gouge, Puncture, Slit Throat and Piercing Shriek have cast reports.
    sounds={"Shadow Steps": 12225, "Shadow Cloak": 12247},
    combos=(
        {"talent": "Shadow of Erosion", "spend_cd": "Blade Fury Dance"},
    ),
    # tried in game (2026-12-10): Blade Fury Dance went with 14 combos and took them all (with 22 it took 20);
    # Rapid Sting went with 3-6 and took them all, 26,100 with 3 and 27,500-29,800 with 4-6 against a night's
    # median of 30,600 with 8 or more: 3 is the fewest tried. Not Puncture, though it went with 5 and its text
    # says 4-20: its debuff grows with the combos (1% defence for every 4), a weak one would hold a strong one
    # back for its whole time, and with 4 it would eat the combos of Kidney Strike's critical window
    combo_least={"Blade Fury Dance": 1, "Rapid Sting": 3},
    # (Shadow Cloak takes off magic damage only, which the bot can't tell: once the boss is at us)
    flight=(("Shadow Steps", AT_ONCE), ("Shadow Cloak", STRUCK_SHIELD)),
)

MAGE = ClassPlay(   # study: reponses 2027-01-01-etude-mage-theorie; sounds and times measured live the same day
    "Mage", "ranged", resource="spikes", ice=MageIce,      # (T: the Ice Spikes the arrows built)
    uses={
        # attacks: the general picker; the ice combos (mage.MAGE_RULES) set up Ice Lance
        "Magic Sphere": AUTO,          # base attack
        "Ice Lance": AUTO,             # 3x damage on a frozen or condensed target; uses up the Ice Spikes
        "Ice Storm": AUTO,             # its arc counts once per monster it hits
        "Ice Orb": AUTO,               # the same; Crisp Wisdom's critical hits bring it back
        "Aqua Jet": AUTO,              # a damage over time (no channel): long fights, every target with Ice Finger
        "Blizzard": AUTO,              # no damage figure, for a pack: cast up to 16 yards, 10-yard radius
        "Ice Arrow": AUTO,             # opens on an untouched monster far off; else before Ice Lance (mage.py)
        "Icicle": AUTO,                # no damage figure: a pack, when no other area skill is ready
        "Frost Nova": AUTO,            # by its damage on a pack, and to make room for a channel
        "Crushed Ice Fetters": AUTO,   # a long fight's debuff (the general rule)
        "Chilling Frost": AUTO,        # anti-heal: never pressed while farming (its role)
        # for ourselves
        "Cold Winter": AUTO,           # a free buff outside the global cooldown: in every fight (free_press)
        "Winter Horn": EVERY_FIGHT,    # +30% magic damage 30 s, every 2 minutes; only hard fights before
        # absorbs 38,000 damage for 30 s and keeps hits from breaking our channels while it exists, 30 s
        # cooldown: raised at the first strike and again off cooldown while struck (the player's choice),
        # so the arrow goes under the blows and none is spent on monsters that never reach us.
        # Also the general emergency, before a teleport (teleshield) and walking off from a boss (flight).
        "Ice Shield": STRUCK,
        # 10 s of immunity in which we can neither attack, move nor cast, and not again for 30 s: the
        # general emergency, the very last thing under 25% HP (never raised walking off from a boss, which
        # takes only free shields)
        "Ice Barrier": AUTO,
        "Retract the Barrier": AUTO,   # never pressed: taking the barrier off is the player's
        "Dispel Magic": AUTO,          # our dispel (dispel_now)
        "Teleportation": AUTO,         # teleports are for travel (teleshield: Ice Shield first)
        "Teleportation Portal": AUTO,
    },
    combos=MAGE_RULES,
    wants_on_keys=(("Winter Horn", ("Magic Sphere", "Ice Lance", "Ice Storm", "Ice Orb", "Frost Nova")),),
    # Measured 2027-01-01 (a level 100 Mage): no cast report, the game plays this sound. Blizzard's is the
    # one it plays as the skill is put down (its ice then falls with 12516 every 2 s). Winter Horn sends a
    # cast report, as any skill.
    sounds={"Cold Winter": 12530, "Ice Barrier": 12531, "Ice Shield": 12532, "Retract the Barrier": 12550,
            "Blizzard": 12481},
    placed=("Blizzard",),
    # where the sounds can't be heard (an older agent): pressed once, their cooldown trusted
    unheard=("Ice Shield", "Ice Barrier", "Cold Winter", "Blizzard"),
    flight=(("Ice Shield", AT_ONCE),),
    # 2 minutes of cooldown: spent on a dungeon's first monster, it is missing at the boss
    spare_inside=("Winter Horn",),
)

WARRIOR = ClassPlay(        # from the skill texts only, no study yet
    "Warrior", "melee", follows=True, resource="rage",
    # 200 rage and 10,000 mana for 16,000 on one monster: two Executes, 100 rage each, give 36,000
    uses={"Whirlwind Slash": PACK_ONLY, "Suppress": TARGET_DODGED},
)

ORC = ClassPlay("Orc", "melee", follows=True, resource="rage", uses={"Vengeance": WE_DODGED})

# The other classes: how they fight and what they gather. Their skills keep the general rules (the
# Warrior's Whirlwind Slash and the strikes after a dodge aside), and their combos stay in
# combos.RULES until each is studied like the Elf, the Priest, the Witcher, the Hunter, the Assassin
# and the Mage.
PLAYS: dict[str, ClassPlay] = {p.name: p for p in (
    WARRIOR,
    ORC,
    ASSASSIN,
    HUNTER,
    MAGE,
    ELF,
    PRIEST,
    WITCHER,
)}

UNKNOWN = ClassPlay("", "")       # neither melee nor ranged: no class rule applies


def of(cls: str | None) -> ClassPlay:
    """The profile of a class; an unknown or missing class plays by the general rules alone."""
    return PLAYS.get(cls or "", UNKNOWN)


def melee() -> set[str]:
    return {p.name for p in PLAYS.values() if p.style == "melee"}


def followers() -> set[str]:
    return {p.name for p in PLAYS.values() if p.follows}


def all_combos() -> list[Rule]:
    """Every class's own combo rules, for a book whose class isn't known."""
    return [r for p in PLAYS.values() for r in p.combos]


def module_for(cls: str | None) -> type[ElfChain] | None:
    """The combo module of a class; a book that couldn't tell its class gets the one there is,
    as it gets every class's combo rules (combos.rules_for): its skills say whose it is."""
    if cls in PLAYS:
        return PLAYS[cls].module
    return next((p.module for p in PLAYS.values() if p.module is not None), None)


def kept(play: ClassPlay, talents: Collection[str]) -> set[str]:
    """Skills an activated talent of the class wants on every target (keep) or cast into another
    (while_on): they aren't held back for long fights (Divine Whip: Mind Whip)."""
    out: set[str] = set()
    for r in play.combos:
        if r["talent"] and r["talent"] not in talents:
            continue
        if "keep" in r:
            out.add(r["keep"])
        elif "while_on" in r:
            out.add(r["while_on"][0])
    return out


def all_sounds() -> dict[str, int]:
    return {name: n for p in PLAYS.values() for name, n in p.sounds.items()}


def all_talent_names() -> dict[str, str]:
    """Every class's talent_names (a talent's text names its own class's skills only)."""
    return {said: name for p in PLAYS.values() for said, name in p.talent_names.items()}
