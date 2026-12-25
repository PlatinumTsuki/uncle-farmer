"""Importing character settings refuses a file that isn't a character's, and still takes every one that is.

The first import took any JSON object that had one key in common with a profile: the application's own
settings.json (it shares game_speech) was one, and after a confirmation it reset the character to almost
nothing. A file without the export's envelope now has to hold a mark of a saved profile
(settings.PROFILE_MARKS), or a choice that only a profile has without looking like the app's settings or
a plan, and its refusal says what the file looks like when it is another file of the app. The files here
are the real ones, written by the code that writes them; every kind of file that has to keep working is
read again."""

from __future__ import annotations

import codecs
import copy
import json
import os
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import as_kind

from unclefarmer import catalog, i18n, paths, settings
from unclefarmer.engine import plan as plans
from unclefarmer.gui.mainparts import editing

APP_TEXT = "application's settings file (settings.json)"
PLAN_TEXT = "this looks like a plan"
GENERAL_TEXT = "doesn't contain any character settings"
ENVELOPE_TEXT = "isn't an Uncle Farmer character-settings file"
UNREADABLE_TEXT = "couldn't read the file"
NOT_A_FILE_TEXT = "this isn't a character-settings file"
MENU_ADVICE = "open the Character menu and choose Export character settings"


def put(tmp_path: Path, content: Any, name: str = "picked.json") -> Path:
    """A file the player picks: bytes as they are, text as UTF-8, anything else as JSON."""
    path = tmp_path / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    elif isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_text(json.dumps(content), encoding="utf-8")
    return path


def refused(path: Path | str) -> str:
    with pytest.raises(ValueError) as caught:
        settings.read_profile_export(str(path))
    return str(caught.value)


def real_app_settings() -> Path:
    """settings.json as the app writes it: every default, saved from load_app()."""
    settings.save_app(settings.load_app())
    return Path(paths.SETTINGS)


def real_plan(**filled: Any) -> Path:
    plans.save(dict(plans.PLAN_DEFAULTS, name="Night", spots=[dict(plans.new_step(5281))], **filled))
    return Path(plans.path("Night"))


def hero() -> str:
    return settings.character_profile("Hero", 7, "S1")


def snapshot() -> dict[str, bytes]:
    """Every file the app keeps that an import could touch, by path: the settings and both folders."""
    seen: dict[str, bytes] = {}
    for path in [paths.SETTINGS] + [os.path.join(folder, name) for folder in (paths.PROFILES, paths.PLANS)
                                    for name in os.listdir(folder)]:
        if os.path.exists(path):
            with open(path, "rb") as f:
                seen[path] = f.read()
    return seen


# ---------------------------------------------------------------- the files that must be refused
def test_the_real_settings_file_shares_a_key_with_a_profile_and_is_refused_by_name() -> None:
    path = real_app_settings()
    written = json.loads(path.read_text(encoding="utf-8"))
    assert set(written) & set(settings.PROFILE_DEFAULTS)            # the premise of the defect: a name in common
    got = refused(path)
    assert APP_TEXT in got and MENU_ADVICE in got and "not a character's" in got


def test_the_real_settings_file_after_some_use_is_refused_the_same_way() -> None:
    settings.save_app(settings.load_app())
    settings.update_app({"game_speech": "always", "language": "fr", "last_runs": {"Hero": "plan:Night"},
                         "chat_filters": [{"name": "trade"}], "added_by_a_newer_version": 1})
    assert APP_TEXT in refused(paths.SETTINGS)


def test_the_apps_default_settings_as_they_are_in_the_code_are_refused(tmp_path: Path) -> None:
    for raw in (dict(settings.APP_DEFAULTS), dict(settings.APP_DEFAULTS, game_speech="always")):
        assert APP_TEXT in refused(put(tmp_path, raw))


@pytest.mark.parametrize("raw", [
    {"game_speech": "always"},                                      # the one name the app and a profile share
    {"game_speech": "always", "language": "fr"},                    # one key of the app's own is not enough to say so
    {"speak": True},
])
def test_one_shared_or_one_own_key_gets_the_general_text_not_a_guess(raw: dict[str, Any], tmp_path: Path) -> None:
    got = refused(put(tmp_path, raw))
    assert GENERAL_TEXT in got and APP_TEXT not in got and PLAN_TEXT not in got


def test_a_real_plan_is_refused_as_a_plan() -> None:
    got = refused(real_plan())
    assert PLAN_TEXT in got and "Plans tab" in got and "Applications key" in got and MENU_ADVICE in got


def test_a_plan_that_fills_the_two_keys_it_shares_with_a_profile_is_still_refused_as_a_plan() -> None:
    path = real_plan(drop_keep_minutes=60, level_keep_xp=5000)
    assert {"drop_keep_minutes", "level_keep_xp"} <= set(json.loads(path.read_text(encoding="utf-8")))
    assert PLAN_TEXT in refused(path)


def test_a_plan_with_nothing_of_its_own_filled_in_gets_the_general_text(tmp_path: Path) -> None:
    for raw in ({"drop_keep_minutes": 5, "level_keep_xp": 100}, {"name": "A"}, {"name": "A", "drop_keep_minutes": 5}):
        got = refused(put(tmp_path, raw))
        assert GENERAL_TEXT in got and PLAN_TEXT not in got


def test_a_plan_export_picked_here_is_named_a_plan_not_an_unknown_file(tmp_path: Path) -> None:
    real_plan()
    target = tmp_path / "Night.unclefarmer-plan.json"
    plans.export("Night", str(target))
    got = refused(target)
    assert PLAN_TEXT in got and ENVELOPE_TEXT not in got and "settings.json" not in got


@pytest.mark.parametrize("format_value", ["other", ["unclefarmer-plan"], None, 5, ""])
def test_any_other_envelope_keeps_the_existing_text(format_value: Any, tmp_path: Path) -> None:
    got = refused(put(tmp_path, {"format": format_value, "version": 1, "character": "Hero", "settings": {}}))
    assert ENVELOPE_TEXT in got


def test_a_wrong_version_or_a_missing_part_of_the_envelope_keeps_its_own_text(tmp_path: Path) -> None:
    fmt = settings.PROFILE_EXPORT_FORMAT
    assert "unsupported version" in refused(put(tmp_path, {"format": fmt, "version": 99, "character": "A", "settings": {}}))
    assert "no character name" in refused(put(tmp_path, {"format": fmt, "version": 1, "character": " ", "settings": {}}))
    assert "no settings" in refused(put(tmp_path, {"format": fmt, "version": 1, "character": "A", "settings": []}))


def test_a_hand_written_file_with_the_apps_keys_and_a_mark_is_still_taken(tmp_path: Path) -> None:
    """The marks come first: nothing a file could do before is refused now, whatever else it holds."""
    raw = dict(settings.APP_DEFAULTS, attack_gap=0.9, pk_mode=2)
    _source, got = settings.read_profile_export(str(put(tmp_path, raw)))
    assert got["attack_gap"] == 0.9 and got["pk_mode"] == 2
    raw = dict(settings.APP_DEFAULTS, drop_keep_minutes=3, name="x", spots=[], attack_keys=["q"])
    assert settings.read_profile_export(str(put(tmp_path, raw, "two.json")))[1]["attack_keys"] == ["q"]


# ---------------------------------------------------------------- the files that must keep working
def test_an_export_goes_from_one_character_to_another_with_its_choices_and_without_its_facts(tmp_path: Path) -> None:
    bob = "Bob"
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.7, scan={"class": "Hunter"},
                                       hearth_home="Tulip City"))
    settings.save_profile(bob, dict(settings.PROFILE_DEFAULTS, attack_gap=0.2, scan={"class": "Priest"},
                                    hearth_home="Rose Town"))
    export = tmp_path / "hero.unclefarmer-profile.json"
    settings.export_profile(hero(), str(export))
    source, got = settings.read_profile_export(str(export))
    assert source == hero()
    settings.import_profile(bob, got)
    after = settings.load_profile(bob)
    assert after["attack_gap"] == 0.7
    assert after["scan"] == {"class": "Priest"} and after["hearth_home"] == "Rose Town"
    assert settings.load_profile(hero())["scan"] == {"class": "Hunter"}


def text_variants(text: str) -> dict[str, bytes]:
    """The same file as the editors a player may have used write it."""
    return {
        "plain": text.encode("utf-8"),
        "byte order mark": codecs.BOM_UTF8 + text.encode("utf-8"),
        "windows line ends": text.replace("\n", "\r\n").encode("utf-8"),
        "both": codecs.BOM_UTF8 + text.replace("\n", "\r\n").encode("utf-8"),
        "utf-16 (Notepad's Unicode, PowerShell's >)": codecs.BOM_UTF16_LE + text.encode("utf-16-le"),
        "utf-16 big endian": codecs.BOM_UTF16_BE + text.encode("utf-16-be"),
        "utf-16 without a mark": text.encode("utf-16-le"),
        "utf-32": codecs.BOM_UTF32_LE + text.encode("utf-32-le"),
    }


def test_an_export_is_read_whatever_way_the_player_saved_the_file(tmp_path: Path) -> None:
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.7, future_key="caf\u00e9"))
    export = tmp_path / "hero.unclefarmer-profile.json"
    settings.export_profile(hero(), str(export))
    expected = settings.read_profile_export(str(export))
    for how, content in text_variants(export.read_text(encoding="utf-8")).items():
        got = settings.read_profile_export(str(put(tmp_path, content, "variant.json")))
        assert got == expected, how
        assert got[1]["future_key"] == "caf\u00e9", how


def test_a_saved_profile_is_read_as_it_is_and_after_notepad_has_touched_it(tmp_path: Path) -> None:
    settings.save_profile("Atomix", dict(settings.PROFILE_DEFAULTS, attack_gap=0.65))
    saved = Path(settings.profile_path("Atomix"))
    expected = settings.read_profile_export(str(saved))
    assert expected[0] == "Atomix" and expected[1]["attack_gap"] == 0.65
    for how, content in text_variants(saved.read_text(encoding="utf-8")).items():
        assert settings.read_profile_export(str(put(tmp_path, content, "Atomix.json"))) == expected, how


def test_a_profile_of_an_identified_character_is_read_as_it_is(tmp_path: Path) -> None:
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.55))
    shared = tmp_path / "shared.json"
    shared.write_bytes(Path(settings.profile_path(hero())).read_bytes())
    _source, got = settings.read_profile_export(str(shared))
    assert got["attack_gap"] == 0.55 and "_unclefarmer_character_identity" not in got


def test_a_file_with_a_few_settings_is_taken_and_resets_the_rest(tmp_path: Path) -> None:
    """A hand-reduced file is taken, with or without a mark, when it holds a choice only a profile has:
    every other choice of the character goes back to its default, which is what an import does
    ("replaces every choice", and the question says so when the file leaves some out)."""
    for raw in ({"pk_mode": 2, "attack_gap": 0.8}, {"pk_mode": 2}, {"_unclefarmer_character_identity": "Hero\x1fS1\x1f7"},
                {"attack_gap": 0.8, "hp_potion": "Small"}):
        _source, got, left_out = settings.read_profile_import(str(put(tmp_path, raw)))
        assert got["hp_potion"] == raw.get("hp_potion", settings.PROFILE_DEFAULTS["hp_potion"]) and left_out
        assert got["attack_gap"] == raw.get("attack_gap", settings.PROFILE_DEFAULTS["attack_gap"])


@pytest.mark.parametrize("named", [
    {"only_this_run": True}, {"skip_before_on_farm": False}, {"attack_range": 7}, {"mp_use": False},
    {"hp_below": 80}, {"mp_below": 40}, {"hp_cooldown": 3.0}, {"pet_hp_below": 50}, {"pet_hp_cooldown": 10.0},
    {"sheet_every": 60}, {"no_damage_timeout": 15.0}, {"bag_full_at": 90},
    {"panic_below": 25, "panic_after": 10.0}], ids=lambda named: "+".join(named))
def test_what_a_file_with_a_few_settings_names_is_kept_as_written(tmp_path: Path, named: dict[str, Any]) -> None:
    """Each of these is an old default that a saved profile of an older version gets changed once. A file
    with only some choices is no such profile: the player named them."""
    path = put(tmp_path, dict(named, attack_gap=0.8))
    _source, got, _left = settings.read_profile_import(str(path))
    assert {key: got[key] for key in named} == named
    settings.import_profile(hero(), got)
    saved = settings.load_profile(hero())                       # ... and still once saved and loaded again
    assert {key: saved[key] for key in named} == named


@pytest.mark.parametrize("marks", [
    {"attack_keys": ["q"]}, {"pk_mode": 2}, {"_unclefarmer_character_identity": "Hero\x1fS1\x1f7"},
    {"attack_keys": ["q"], "pk_mode": 2}, {"attack_keys": ["q"], "hp_key": "auto"},
    {"attack_keys": ["q"], "sheet_every": 300}, {"hp_key": "auto", "sheet_every": 300}],
    ids=lambda marks: "+".join(marks))
def test_a_hand_made_file_keeps_what_it_names_even_beside_a_mark_of_a_profile(
        tmp_path: Path, marks: dict[str, Any]) -> None:
    """The attack keys or the PK mode make a file a character's, not a profile an older version saved."""
    named = {"only_this_run": True, "skip_before_on_farm": False, "attack_range": 7}
    _source, got, _left = settings.read_profile_import(str(put(tmp_path, {**marks, **named})))
    assert {key: got[key] for key in named} == named
    settings.import_profile(hero(), got)
    saved = settings.load_profile(hero())                       # ... and still once saved and loaded again
    assert {key: saved[key] for key in named} == named


def test_an_older_saved_profile_is_still_brought_up_to_date_on_import(tmp_path: Path) -> None:
    # as a version of the app saved it: every value it knew, its old defaults among them, and no mark
    # of a one-time change
    saved: dict[str, Any] = {"attack_keys": ["j"], "hp_key": "auto", "sheet_every": 60, "pk_mode": 2,
                             "only_this_run": True, "skip_before_on_farm": False, "attack_range": 7}
    export = {"format": settings.PROFILE_EXPORT_FORMAT, "version": 1, "character": "Old", "settings": saved}
    for raw in (saved, export, {"format": export["format"], "version": 1, "character": "Old",
                                "settings": {"only_this_run": True}}):
        _source, got, _left = settings.read_profile_import(str(put(tmp_path, raw)))
        assert got["only_this_run"] is False, raw
    _source, got, _left = settings.read_profile_import(str(put(tmp_path, saved)))
    assert got["skip_before_on_farm"] is True and got["attack_range"] == "auto" and got["sheet_every"] == 600


def test_every_saved_profile_holds_what_tells_it_from_a_hand_made_file() -> None:
    """An import brings a plain file up to date only when it holds all of SAVED_PROFILE_KEYS: no step of
    an upgrade may take one out of a profile, and an export keeps them."""
    upgraded = settings._upgrade(copy.deepcopy(settings.PROFILE_DEFAULTS))     # pyright: ignore[reportPrivateUsage]
    keys = set(settings.SAVED_PROFILE_KEYS)
    assert keys <= set(upgraded) and not keys & settings.CHARACTER_SPECIFIC_PROFILE_KEYS


def test_every_one_time_change_of_a_default_has_its_mark_listed() -> None:
    upgraded = settings._upgrade(copy.deepcopy(settings.PROFILE_DEFAULTS))     # pyright: ignore[reportPrivateUsage]
    assert set(upgraded) - set(settings.PROFILE_DEFAULTS) == set(settings.ONE_TIME_MARKS)


def test_a_file_that_holds_only_what_one_character_learnt_is_refused(tmp_path: Path) -> None:
    facts: tuple[dict[str, Any], ...] = ({"hearth_home": "Rose Town"},
                                         {"login_email": "me@example.com", "scan": {"class": "Mage"}},
                                         {"autopilot_schedule": "abc123", "gathering_areas": {}})
    for raw in facts:
        assert GENERAL_TEXT in refused(put(tmp_path, raw)), raw
    _source, got, _left = settings.read_profile_import(str(put(tmp_path, {"hearth_home": "Rose Town",
                                                                           "attack_gap": 0.8})))
    assert got["attack_gap"] == 0.8 and got.get("hearth_home") != "Rose Town"


def test_a_few_settings_in_a_file_that_looks_like_the_apps_or_a_plan_are_refused(tmp_path: Path) -> None:
    assert APP_TEXT in refused(put(tmp_path, {"attack_gap": 0.8, "language": "fr", "speak": True}))
    assert PLAN_TEXT in refused(put(tmp_path, {"attack_gap": 0.8, "name": "Night", "spots": []}, "two.json"))


def first_version_export() -> dict[str, Any]:
    """An export as the first version wrote it: the envelope, and a profile that still holds what only
    its character knew (scan, hearthstone home, account, schedule, identity), plus a key from the future."""
    return {"format": settings.PROFILE_EXPORT_FORMAT, "version": 1, "character": "Old",
            "settings": {"attack_gap": 0.6, "scan": {"class": "Mage"}, "hearth_home": "Far Town",
                         "login_email": "me@example.com", "autopilot_schedule": "abc123",
                         "_unclefarmer_character_identity": "Old\x1fS1\x1f4", "future_key": 7}}


def test_an_old_export_without_a_mark_of_a_profile_is_taken_and_cleaned(tmp_path: Path) -> None:
    source, got = settings.read_profile_export(str(put(tmp_path, first_version_export())))
    assert source == "Old" and got["attack_gap"] == 0.6 and got["future_key"] == 7
    assert not settings.CHARACTER_SPECIFIC_PROFILE_KEYS & set(got)               # what only that character knew stays out


def test_an_envelope_with_no_settings_in_it_is_still_taken(tmp_path: Path) -> None:
    raw: dict[str, Any] = {"format": settings.PROFILE_EXPORT_FORMAT, "version": 1, "character": "Empty", "settings": {}}
    source, got = settings.read_profile_export(str(put(tmp_path, raw)))
    assert source == "Empty" and got["attack_gap"] == settings.PROFILE_DEFAULTS["attack_gap"]


def test_an_old_export_imported_then_saved_again_loses_nothing(tmp_path: Path) -> None:
    """Compatibility: what an import writes is read and saved by the app without a change, and the key
    from a newer version is still there."""
    settings.import_profile("Dest", settings.read_profile_export(str(put(tmp_path, first_version_export())))[1])
    path = Path(settings.profile_path("Dest"))
    first = json.loads(path.read_text(encoding="utf-8"))
    settings.save_profile("Dest", settings.load_profile("Dest"))
    assert json.loads(path.read_text(encoding="utf-8")) == first
    assert first["future_key"] == 7 and first["attack_gap"] == 0.6


def test_an_import_of_one_character_into_another_keeps_the_other_ones_own_and_brings_none_of_the_sources(
        tmp_path: Path) -> None:
    own = {"scan": {"class": "Priest"}, "hearth_home": "Rose Town", "login_email": "bob@example.com",
           "gathering_areas": {"north|mining": {"level": 3}}, "gathering_refused": {"5281": 2},
           "autopilot_schedule": "bobs"}
    theirs = {"scan": {"class": "Hunter"}, "hearth_home": "Tulip City", "login_email": "hero@example.com",
              "gathering_areas": {"south|herbs": {"level": 9}}, "gathering_refused": {"5361": 4},
              "autopilot_schedule": "heros"}
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS, attack_gap=0.2, **own))
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.7, **theirs))
    hero_before = Path(settings.profile_path(hero())).read_bytes()
    export = tmp_path / "hero.unclefarmer-profile.json"
    settings.export_profile(hero(), str(export))
    settings.import_profile("Bob", settings.read_profile_export(str(export))[1])
    after = settings.load_profile("Bob")
    assert after["attack_gap"] == 0.7
    for key, value in own.items():
        assert after[key] == value, key
    assert Path(settings.profile_path(hero())).read_bytes() == hero_before


def test_an_import_replaces_the_destination_so_what_this_version_doesnt_know_of_it_goes_too() -> None:
    """PINNED AS IT IS: import_profile replaces the destination. It writes the file's choices over it and
    keeps only what is the character's alone, so a key of a newer version, or a fact the bot learnt for
    it (gem_fees), is gone unless the file carries it."""
    settings.save_profile("Dest", dict(settings.PROFILE_DEFAULTS, future_key=9, gem_fees={"ruby": 3}))
    settings.import_profile("Dest", dict(settings.PROFILE_DEFAULTS, attack_gap=0.8))
    after = settings.load_profile("Dest")
    assert after["attack_gap"] == 0.8 and "future_key" not in after and "gem_fees" not in after


# ---------------------------------------------------------------- the files that can't be read at all
@pytest.mark.parametrize("content", [
    b"", b"   \r\n  ", b"\xef\xbb\xbf", b"\xef\xbb\xbf \r\n", b"\xef\xbb\xbf\xef\xbb\xbf",      # nothing, spaces, a stray byte order mark
    codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE, codecs.BOM_UTF32_LE,                              # "Unicode" saved with nothing typed
])
def test_an_empty_file_says_it_is_empty_in_plain_words(content: bytes, tmp_path: Path) -> None:
    assert refused(put(tmp_path, content)) == UNREADABLE_TEXT + ": it is empty"


@pytest.mark.parametrize("content, where", [
    ("{", "line 1, column 2"),
    ("not json at all", "line 1, column 1"),
    ("{'single': 'quotes'}", "line 1, column 2"),
    ('{"pk_mode": 2,}', "line 1, column 14"),                                  # a comma too many, as a hand edit leaves one
    ('{\n  "pk_mode": 2,\n  "attack_gap": \n}', "line 4, column 1"),
    ('{"pk_mode": 2} and then some more', "line 1, column 16"),
    ('{"format": "x"', "line 1, column 15"),                                    # a file cut short
])
def test_a_file_that_is_not_json_says_so_and_where_not_with_the_parsers_words(
        content: str, where: str, tmp_path: Path) -> None:
    got = refused(put(tmp_path, content))
    assert got == UNREADABLE_TEXT + f": it isn't a valid JSON file ({where})"
    assert "Expecting" not in got and "char " not in got and "delimiter" not in got


def test_a_number_the_parser_refuses_is_refused_in_plain_words_too(tmp_path: Path) -> None:
    """Python's own limit on a number of thousands of digits is a ValueError that is not a JSON one, and
    its text is a paragraph about sys.set_int_max_str_digits."""
    got = refused(put(tmp_path, '{"pk_mode": ' + "9" * 5000 + "}"))
    assert got == UNREADABLE_TEXT + ": it isn't a valid JSON file"
    assert "limit" not in got and "digits" not in got


def test_a_missing_file_names_the_file(tmp_path: Path) -> None:
    got = refused(tmp_path / "gone.json")
    assert got.startswith(UNREADABLE_TEXT) and "gone.json" in got


@pytest.mark.parametrize("content", ["[]", "[1]", "5", "null", '"text"', "true", "[{}]"])
def test_a_json_file_that_is_not_an_object_is_not_a_character_file(content: str, tmp_path: Path) -> None:
    assert refused(put(tmp_path, content)) == NOT_A_FILE_TEXT


def test_an_empty_object_gets_the_general_text(tmp_path: Path) -> None:
    assert GENERAL_TEXT in refused(put(tmp_path, "{}"))


@pytest.mark.parametrize("opening", ["[", '{"a":', '[{"a":'])
def test_a_file_nested_far_too_deep_is_refused_not_a_crash(opening: str, tmp_path: Path) -> None:
    assert refused(put(tmp_path, opening * 100_000)) == NOT_A_FILE_TEXT


def nested_file(levels: int, inside: str = "") -> str:
    """A file with a mark, whose objects and lists are `levels` deep in all (the top object is level 1;
    from 2 on, a list inside a list). `inside` wraps it: '{"settings": %s}' puts it a level down."""
    deep = '{"pk_mode": 2, "x": ' + "[" * (levels - 1) + "]" * (levels - 1) + "}"
    return inside % deep if inside else deep


@pytest.mark.parametrize("levels", [settings.MAX_NESTING + 1, 100, 300, 450, 495, 900, 2000, 5000])
def test_a_file_that_holds_a_mark_and_nests_too_deep_is_refused_not_a_crash(levels: int, tmp_path: Path) -> None:
    """The file the parser takes and the first copy of it cannot: from about 480 levels the copy raised
    RecursionError, which the window's handler (it catches ValueError) showed as a traceback. And a file
    of 100 to 450 levels was taken, written into the profile, and then overflowed the stack when it was
    loaded again from a deeper one: the next test is the same import at the limit, and it holds."""
    assert refused(put(tmp_path, nested_file(levels))) == NOT_A_FILE_TEXT


@pytest.mark.parametrize("levels", [settings.MAX_NESTING + 1, 900])
def test_an_export_whose_settings_nest_too_deep_is_refused_the_same_way(levels: int, tmp_path: Path) -> None:
    envelope = ('{"format": "%s", "version": 1, "character": "Hero", "settings": %%s}'
                % settings.PROFILE_EXPORT_FORMAT)
    assert refused(put(tmp_path, nested_file(levels, envelope))) == NOT_A_FILE_TEXT


def deeper(frames: int, then: Callable[[], Any]) -> Any:
    """Call then() from `frames` calls further down, as a window's handler is called from the event loop."""
    return deeper(frames - 1, then) if frames else then()


def test_a_file_taken_at_the_limit_goes_through_the_whole_import_and_loads_again_from_a_deep_stack(
        tmp_path: Path) -> None:
    """MAX_NESTING is as deep as a file may be and still be a safe thing to write into a profile: it is
    taken (the level before the first refused one), and what is made of it can be imported, loaded and
    saved again from 300 calls down, which is far deeper than the window's handler is."""
    path = put(tmp_path, nested_file(settings.MAX_NESTING))
    assert refused(put(tmp_path, nested_file(settings.MAX_NESTING + 1), "one_more.json")) == NOT_A_FILE_TEXT

    def whole_import() -> dict[str, Any]:
        _source, got = settings.read_profile_export(str(path))
        settings.import_profile("Dest", got)
        settings.save_profile("Dest", settings.load_profile("Dest"))
        return settings.load_profile("Dest")
    after = deeper(300, whole_import)
    assert after["pk_mode"] == 2 and isinstance(after["x"], list)


def test_a_stack_too_deep_for_the_copy_is_a_refusal_not_a_traceback(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The depth limit keeps a file out of this; what is left is a window already deep in calls, where
    the copy of even a small file can overflow. The error is still a ValueError, so the window says it."""
    path = put(tmp_path, {"pk_mode": 2})

    def overflow(*_args: Any, **_kwargs: Any) -> Any:
        raise RecursionError("maximum recursion depth exceeded")
    with monkeypatch.context() as patch:
        patch.setattr(settings.copy, "deepcopy", overflow)
        assert refused(path) == NOT_A_FILE_TEXT
    assert settings.read_profile_export(str(path))[1]["pk_mode"] == 2          # and nothing was left changed


def test_how_deep_a_value_goes_is_counted_without_recursion() -> None:
    nested = settings._nested_deeper_than                          # pyright: ignore[reportPrivateUsage]
    assert nested(5, 1) is False and nested("text", 1) is False and nested(None, 1) is False
    assert nested({}, 1) is False and nested([], 1) is False and nested({}, 0) is True
    assert nested({"a": 1, "b": [1, 2]}, 2) is False and nested({"a": 1, "b": [1, 2]}, 1) is True
    objects_in_lists = json.loads('{"a": [{"b": [{}]}]}')
    assert nested(objects_in_lists, 5) is False and nested(objects_in_lists, 4) is True
    lists_in_lists = json.loads("[[[[]]]]")
    assert nested(lists_in_lists, 4) is False and nested(lists_in_lists, 3) is True
    wide = {"k%d" % i: [i, {"deep": [i]}] for i in range(1000)}          # wide is not deep
    assert nested(wide, 4) is False and nested(wide, 3) is True
    many: list[Any] = [[]] * 100_000
    assert nested(many, 2) is False
    tower: list[Any] = []
    for _level in range(100_000):                                          # built by a loop: a value no recursion made
        tower = [tower]
    assert nested(tower, settings.MAX_NESTING) is True


def test_the_guide_gives_the_depth_the_code_allows() -> None:
    guide = Path(__file__).resolve().parent.parent / "docs" / "USER_GUIDE.md"
    assert f"nested more than {settings.MAX_NESTING} levels deep" in guide.read_text(encoding="utf-8")


def test_the_real_files_of_the_app_nest_far_less_than_the_limit(tmp_path: Path) -> None:
    """A real profile nests a handful of levels: the limit is for a file nobody wrote by hand."""
    nested = settings._nested_deeper_than                          # pyright: ignore[reportPrivateUsage]
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, scan={"class": "Hunter", "skills": [{"id": 1, "keys": ["q"]}]},
                                       gathering_areas={"north|mining": {"level": 3, "places": [[1, 2], [3, 4]]}}))
    export = tmp_path / "hero.unclefarmer-profile.json"
    settings.export_profile(hero(), str(export))
    for path in (Path(settings.profile_path(hero())), export):
        assert not nested(json.loads(path.read_text(encoding="utf-8")), settings.MAX_NESTING // 4)
    assert not nested(settings.PROFILE_DEFAULTS, settings.MAX_NESTING // 4)


@pytest.mark.parametrize("content", [
    '{"pk_mode": 2, "note": "caf\u00e9"}'.encode("cp1252"),          # saved as "ANSI" with an accent
    b"\x89PNG\r\n\x1a\n\x00\x00",                                    # a picture
    codecs.BOM_UTF16_LE + b"{\x00\"",                                 # UTF-16 cut in the middle of a letter
])
def test_a_file_that_isnt_text_is_refused_in_plain_words_not_a_codec_message(content: bytes, tmp_path: Path) -> None:
    got = refused(put(tmp_path, content))
    assert got.startswith(UNREADABLE_TEXT) and "UTF-8" in got and "Notepad" in got
    assert "codec" not in got and "position" not in got


def test_a_mark_with_a_value_of_the_wrong_kind_is_refused_by_the_check_of_the_values(tmp_path: Path) -> None:
    for raw in ({"attack_keys": 5}, {"pk_mode": "often"}, {"pk_mode": 2, "attack_gap": "wide"}):
        assert "invalid setting" in refused(put(tmp_path, raw))


# ---------------------------------------------------------------- a refusal changes nothing
def test_a_refused_file_leaves_every_file_of_the_app_as_it_was(tmp_path: Path) -> None:
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS, attack_gap=0.2))
    real_app_settings()
    real_plan()
    before = snapshot()
    listing = sorted(os.listdir(paths.PROFILES)), sorted(os.listdir(paths.PLANS))
    for path in (Path(paths.SETTINGS), Path(plans.path("Night")), put(tmp_path, "{"), put(tmp_path, "[1]", "b.json"),
                 put(tmp_path, {"game_speech": "always"}, "c.json"), put(tmp_path, b"\xff\xfe\x00", "d.json")):
        refused(path)
    assert snapshot() == before
    assert (sorted(os.listdir(paths.PROFILES)), sorted(os.listdir(paths.PLANS))) == listing      # no .corrupt, nothing new


# ---------------------------------------------------------------- the rule can't drift away from the files
def test_no_mark_of_a_profile_is_a_key_of_the_apps_settings_or_of_a_plan() -> None:
    for mark in settings.PROFILE_MARKS:
        assert mark not in settings.APP_DEFAULTS and mark not in plans.PLAN_DEFAULTS
        assert mark not in settings.AppSettings.model_fields and mark not in plans.Plan.model_fields
    assert {"attack_keys", "pk_mode"} <= set(settings.PROFILE_DEFAULTS) & set(settings.Profile.model_fields)


def test_the_apps_settings_and_a_plan_each_have_keys_of_their_own_to_be_told_by() -> None:
    """What the wording of a refusal relies on: far more keys than LOOK_ALIKE_KEYS that a profile lacks."""
    app_only = set(settings.APP_DEFAULTS) - set(settings.PROFILE_DEFAULTS)
    plan_only = set(plans.PLAN_DEFAULTS) - set(settings.PROFILE_DEFAULTS)
    assert len(app_only) >= 2 * settings.LOOK_ALIKE_KEYS and len(plan_only) >= 2 * settings.LOOK_ALIKE_KEYS


def test_every_profile_the_app_saves_holds_a_mark_so_it_can_be_imported_again(tmp_path: Path) -> None:
    def marked(key: str) -> bool:
        data = json.loads(Path(settings.profile_path(key)).read_text(encoding="utf-8"))
        return any(mark in data for mark in settings.PROFILE_MARKS) and set(settings.SAVED_PROFILE_KEYS) <= set(data)

    settings.save_profile("Plain", dict(settings.PROFILE_DEFAULTS))                     # from the defaults
    settings.save_profile("Fresh", settings.load_profile("Fresh"))                      # a new character, as a run makes it
    settings.save_profile(hero(), settings.load_profile(hero()))                        # an identified one
    changed = settings.load_profile("Plain")
    changed["attack_gap"] = 0.9
    settings.save_profile("Plain", changed)                                             # edited and saved again
    settings.remember_character_account(hero(), "me@example.com")
    settings.import_profile("Fresh", settings.read_profile_export(str(put(tmp_path, first_version_export())))[1])
    for key in ("Plain", "Fresh", hero()):
        assert marked(key), key
        saved = Path(settings.profile_path(key))
        assert settings.read_profile_export(str(saved))[1]["attack_gap"] == settings.load_profile(key)["attack_gap"]


def test_the_same_files_are_accepted_and_refused_in_every_language(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The language only words a refusal: the same files are taken and the same are refused."""
    refusing = [real_app_settings(), real_plan(), put(tmp_path, {"game_speech": "always"}, "a.json"),
                put(tmp_path, "[1]", "d.json"), put(tmp_path, {"name": "x", "spots": []}, "f.json")]
    taken = [put(tmp_path, {"pk_mode": 2}, "b.json"), put(tmp_path, first_version_export(), "c.json")]

    def outcomes() -> list[bool]:
        results: list[bool] = []
        for path in refusing + taken:
            try:
                settings.read_profile_export(str(path))
                results.append(True)
            except ValueError:
                results.append(False)
        return results
    english_texts = [refused(path) for path in refusing]
    assert outcomes() == [False] * len(refusing) + [True] * len(taken)
    assert len(set(english_texts)) >= 4                                          # (the settings, the plan, the general text, the list)
    monkeypatch.setattr(paths, "LANG", str(tmp_path / "lang"))
    catalog.compile_catalog(str(tmp_path / "lang"), "xx", {"language": "xx"}, [(t, "XX " + t) for t in english_texts])
    i18n.load("xx")
    try:
        assert outcomes() == [False] * len(refusing) + [True] * len(taken)
        assert [refused(path) for path in refusing] == ["XX " + t for t in english_texts]
    finally:
        i18n.load("en")


# ---------------------------------------------------------------- the window: Character, Import character settings
class Screen:
    """What the player sees and answers while the menu entry runs, in place of the file picker, the
    destination list and the message boxes (Mist World and Uncle Farmer are used by keyboard only; the
    natives are the same, these only record and answer)."""

    def __init__(self) -> None:
        self.picked: str | None = None             # the file the picker gives back; None: Escape
        self.yes = True                            # the answer to the question before the import
        self.into = ""                             # the destination to move to in the list ("": keep the suggested one)
        self.pickers = 0
        self.destinations: list[list[str]] = []
        self.errors: list[str] = []
        self.questions: list[str] = []
        self.infos: list[str] = []


@pytest.fixture
def screen(monkeypatch: pytest.MonkeyPatch) -> Screen:
    shown = Screen()
    OK = 5100

    class FileDialog:
        def __init__(self, _parent: object, _title: str, **_kw: object) -> None:
            shown.pickers += 1

        def ShowModal(self) -> int:
            return OK if shown.picked is not None else OK + 1

        def GetPath(self) -> str:
            return shown.picked or ""

        def Destroy(self) -> None:
            pass

    class ChoiceDialog:
        def __init__(self, _parent: object, _message: str, _title: str, choices: list[str]) -> None:
            shown.destinations.append(list(choices))
            self.choices = list(choices)
            self.chosen = 0

        def SetSelection(self, index: int) -> None:
            self.chosen = index

        def GetSelection(self) -> int:
            return self.chosen

        def ShowModal(self) -> int:
            if shown.into:
                self.chosen = self.choices.index(shown.into)         # the player arrows down to it, then Enter
            return OK

        def Destroy(self) -> None:
            pass

    def ask(_parent: object, text: str, _title: str | None = None) -> bool:
        shown.questions.append(text)
        return shown.yes

    monkeypatch.setattr(editing, "wx", SimpleNamespace(FileDialog=FileDialog, SingleChoiceDialog=ChoiceDialog,
                                                       FD_OPEN=1, FD_FILE_MUST_EXIST=2, ID_OK=OK))
    def error(_parent: object, text: str, _title: str | None = None) -> None:
        shown.errors.append(text)

    def info(_parent: object, text: str, _title: str | None = None) -> None:
        shown.infos.append(text)

    monkeypatch.setattr(editing, "error", error)
    monkeypatch.setattr(editing, "info", info)
    monkeypatch.setattr(editing, "ask", ask)
    return shown


def run_import() -> None:
    editing.EditingMixin.import_character_settings(as_kind(editing.EditingMixin, SimpleNamespace()))


WRONG_FILES: dict[str, Callable[[Path], Path]] = {
    "settings.json": lambda tmp: real_app_settings(),
    "plan": lambda tmp: real_plan(),
    "one shared key": lambda tmp: put(tmp, {"game_speech": "always"}),
    "broken": lambda tmp: put(tmp, "{"),
    "not text": lambda tmp: put(tmp, b"\xff\xfe\xfd"),
    "empty": lambda tmp: put(tmp, b""),
    "a mark and 900 levels": lambda tmp: put(tmp, nested_file(900)),          # the copy of it used to raise RecursionError
    "a mark and 450 levels": lambda tmp: put(tmp, nested_file(450)),          # taken once, then too deep to load again
}


@pytest.mark.parametrize("kind", list(WRONG_FILES))
def test_the_window_refuses_a_wrong_file_with_one_box_and_changes_nothing(
        kind: str, screen: Screen, tmp_path: Path) -> None:
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS, attack_gap=0.2))
    path = WRONG_FILES[kind](tmp_path)
    screen.picked = str(path)
    before = snapshot()
    run_import()
    assert screen.errors == ["Couldn't import the settings: " + refused(path)]
    assert screen.destinations == [] and screen.questions == [] and screen.infos == []        # it stops there
    assert snapshot() == before


def test_escape_in_the_file_picker_does_nothing(screen: Screen) -> None:
    before = snapshot()
    run_import()
    assert screen.pickers == 1 and screen.errors == [] and screen.destinations == [] and screen.questions == []
    assert snapshot() == before


def export_of_hero_for_bob(tmp_path: Path) -> Path:
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.7))
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS, attack_gap=0.2))
    export = tmp_path / "hero.unclefarmer-profile.json"
    settings.export_profile(hero(), str(export))
    return export


def test_the_window_asks_first_and_a_no_writes_nothing(screen: Screen, tmp_path: Path) -> None:
    screen.picked = str(export_of_hero_for_bob(tmp_path))
    screen.yes = False
    before = snapshot()
    run_import()
    assert len(screen.questions) == 1 and "Replace the saved Uncle Farmer settings" in screen.questions[0]
    assert screen.errors == [] and screen.infos == []
    assert snapshot() == before and settings.load_profile("Bob")["attack_gap"] == 0.2


def test_the_window_imports_after_a_yes_and_says_so(screen: Screen, tmp_path: Path) -> None:
    screen.picked = str(export_of_hero_for_bob(tmp_path))
    screen.into = "Bob"
    run_import()
    assert screen.errors == [] and len(screen.questions) == 1
    assert len(screen.infos) == 1 and screen.infos[0].startswith("Settings were imported into Bob.")
    assert settings.load_profile("Bob")["attack_gap"] == 0.7
    assert settings.load_profile(hero())["attack_gap"] == 0.7                              # (it was the source's already)
    assert screen.destinations == [["Bob", "Hero - S1"]]


# ---------------------------------------------------------------- who the file comes from
def test_a_saved_profile_of_an_identified_character_names_that_character_as_its_source() -> None:
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.55))
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS))
    saved = settings.profile_path(hero())
    assert os.path.basename(saved) == "Hero--S1--7.json"                           # a file name, the key of no profile
    source, got = settings.read_profile_export(saved)
    assert source == hero() and "_unclefarmer_character_identity" not in got
    names, suggested = editing.import_destinations(source, settings.profiles())
    assert suggested == hero() and names == settings.profiles()                    # the character's own entry, none added
    assert not any("--" in name for name in names)


@pytest.mark.parametrize("identity", [5, "", "   ", None, ["Hero"], {"a": 1}, True])
def test_an_identity_that_is_not_a_name_falls_back_to_the_name_of_the_file(identity: Any, tmp_path: Path) -> None:
    raw = dict(settings.PROFILE_DEFAULTS, _unclefarmer_character_identity=identity)
    source, got = settings.read_profile_export(str(put(tmp_path, raw, "Hero--S1--7.json")))
    assert source == "Hero--S1--7" and "_unclefarmer_character_identity" not in got


def test_a_profile_without_an_identity_is_named_by_its_file_as_before(tmp_path: Path) -> None:
    raw = dict(settings.PROFILE_DEFAULTS, attack_gap=0.4)
    assert settings.read_profile_export(str(put(tmp_path, raw, "Atomix.json")))[0] == "Atomix"
    assert settings.read_profile_export(str(put(tmp_path, raw, "Atomix.unclefarmer-profile.json")))[0] == "Atomix"
    assert settings.read_profile_export(str(put(tmp_path, {"pk_mode": 2}, "okyanus.json")))[0] == "okyanus"


def test_the_question_names_a_character_by_name_and_server_not_by_its_internal_key() -> None:
    replace = editing.import_confirmation("Bob", hero(), exists=True)
    assert "exported from Hero - S1?" in replace and "\x1f" not in replace
    create = editing.import_confirmation(hero(), hero(), exists=False)
    assert "Hero - S1" in create and "\x1f" not in create
    assert "exported from Bob?" in editing.import_confirmation("Atomix", "Bob", exists=True)       # a plain name: as before


def test_the_window_offers_the_character_of_a_saved_profile_not_a_name_made_of_its_file(
        screen: Screen) -> None:
    settings.save_profile(hero(), dict(settings.PROFILE_DEFAULTS, attack_gap=0.55))
    settings.save_profile("Bob", dict(settings.PROFILE_DEFAULTS))
    screen.picked = settings.profile_path(hero())
    run_import()
    assert screen.destinations == [["Bob", "Hero - S1"]]
    assert len(screen.questions) == 1 and "Hero - S1" in screen.questions[0]
    assert "\x1f" not in screen.questions[0] and "Hero--S1--7" not in screen.questions[0]
    assert sorted(os.listdir(paths.PROFILES)) == ["Bob.json", "Hero--S1--7.json"]            # no profile made from a file's name
