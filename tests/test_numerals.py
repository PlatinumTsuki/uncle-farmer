"""Whole numbers typed by the player: any one script's true decimal digits, never "²" and never a mix."""
from __future__ import annotations

from pathlib import Path

import pytest

from unclefarmer import atlas, atlaslib, numerals, phrases, schedule, sounds
from unclefarmer.engine import logout, script
from unclefarmer.gui import plan, teamtab

ARABIC_34 = "٣٤"
PERSIAN_34 = "۳۴"
MIXED = "1٢"                 # ASCII and Arabic-Indic
MIXED_SCRIPTS = "٣۴"    # Arabic-Indic and Persian
ODD = ["²", "¹", "³", "①", "½", "5²"]


@pytest.mark.parametrize(("text", "value"), [("34", 34), (ARABIC_34, 34), (PERSIAN_34, 34), ("007", 7),
                                               ("٠", 0), ("３４", 34)])
def test_true_decimal_digits_are_numbers(text: str, value: int) -> None:
    assert numerals.to_int(text) == value
    assert numerals.is_number(text)


@pytest.mark.parametrize("text", ["", " ", "-3", "1.5", "x", "3 4", MIXED, MIXED_SCRIPTS, "9" * 5000, *ODD])
def test_other_text_is_no_number(text: str) -> None:
    assert numerals.to_int(text) is None
    assert not numerals.is_number(text)


def test_normalize_leaves_what_is_not_a_number() -> None:
    assert numerals.normalize(ARABIC_34) == "34"
    assert numerals.normalize("²") == "²"


# ---------------------------------------------------------------- private messages
def test_a_wait_in_any_script() -> None:
    assert logout.minutes_in(ARABIC_34, 30) == 34
    assert logout.minutes_in(PERSIAN_34 + " min", 30) == 34
    assert logout.minutes_in("", 30) == 30


@pytest.mark.parametrize("text", [MIXED, MIXED_SCRIPTS, "٠٠٠", "١٠٠٠", *ODD])
def test_a_wait_refuses_mixed_exponent_and_out_of_range(text: str) -> None:
    assert logout.minutes_in(text, 30) is None


# ---------------------------------------------------------------- script lines
def test_script_numbers_in_arabic_digits() -> None:
    assert script.check("keep_drop " + ARABIC_34) is None
    assert script.check("keep_level " + PERSIAN_34) is None
    assert script.check("market search max=%s" % ARABIC_34) is None


@pytest.mark.parametrize("line", ["keep_drop {}", "keep_level {}", "market search max={}"])
@pytest.mark.parametrize("text", [MIXED, MIXED_SCRIPTS, *ODD])
def test_script_numbers_refuse_mixed_and_exponents(line: str, text: str) -> None:
    assert script.check(line.format(text)) is not None


def test_script_limits_still_apply_to_arabic_digits() -> None:
    assert script.check("keep_drop ١٤٤١") is not None      # 1441


# ---------------------------------------------------------------- plan editor
def test_cells_in_arabic_and_persian_digits() -> None:
    assert plan.parse_cells("%s,%s; 5,6" % (ARABIC_34, PERSIAN_34), 2) == [[34, 34], [5, 6]]
    assert plan.parse_cells("1,2,%s" % ARABIC_34, 3) == [[1, 2, 34]]


@pytest.mark.parametrize("text", ["12,%s" % MIXED, "12,%s" % MIXED_SCRIPTS, "12,²", "12", "1,2,3", "12,-3"])
def test_cells_refuse_mixed_exponents_and_wrong_counts(text: str) -> None:
    assert plan.parse_cells(text, 2) is None


def test_empty_cells_text_is_no_cell() -> None:
    assert plan.parse_cells("", 2) == []
    assert plan.parse_cells(" ; ", 2) == []


# ---------------------------------------------------------------- team ids
def test_team_ids_in_arabic_digits_are_ids() -> None:
    assert teamtab.names_list("%s, Bob %s" % (ARABIC_34, PERSIAN_34)) == [34, "Bob", 34]


@pytest.mark.parametrize("odd", [MIXED, MIXED_SCRIPTS, *ODD])
def test_team_odd_digits_stay_names(odd: str) -> None:
    assert teamtab.names_list(odd) == [odd]


# ---------------------------------------------------------------- map numbers
def test_map_number_in_arabic_digits(monkeypatch: pytest.MonkeyPatch) -> None:
    number = next(iter(atlas.maps()))
    arabic = "".join(chr(0x660 + int(c)) for c in str(number))
    assert atlas.resolve(arabic) == number
    assert atlaslib.resolve(arabic) == [number]
    assert atlas.resolve(MIXED) is None
    assert atlaslib.resolve("²") == []


# ---------------------------------------------------------------- phrases
def test_phrase_slots_in_arabic_digits(tmp_path: Path) -> None:
    folder = tmp_path / "users" / "7"
    folder.mkdir(parents=True)
    (folder / "phrase").write_text("%s,four\n%s,mixed\n²,lost\n13,over\n" % ("٤", MIXED), encoding="utf-8")
    assert phrases.read(str(tmp_path), 7) == {4: "four"}


# ---------------------------------------------------------------- schedule times
def test_schedule_time_in_persian_digits_and_refusals() -> None:
    assert schedule.parse_time("۰۶:۳۰") == (6, 30)
    for text in ("²:30", "6:%s" % MIXED, "6:%s" % MIXED_SCRIPTS):
        with pytest.raises(ValueError, match="hours:minutes"):
            schedule.parse_time(text)


# ---------------------------------------------------------------- sound ids
def test_sound_ids_in_arabic_digits() -> None:
    assert sounds.IdSet.parse("%s-%s, 5" % ("١٠", "١٢")).ranges == ((5, 5), (10, 12))


@pytest.mark.parametrize("text", [MIXED, MIXED_SCRIPTS, "²", "1-²"])
def test_sound_ids_refuse_mixed_and_exponents(text: str) -> None:
    with pytest.raises(ValueError):
        sounds.IdSet.parse(text)


def test_sound_id_range_limits_hold_in_any_script() -> None:
    with pytest.raises(ValueError, match="between 1 and 99999"):
        sounds.IdSet.parse("١٠٠٠٠٠")
    with pytest.raises(ValueError, match="between 1 and 99999"):
        sounds.IdSet.parse("0")
