# pyright: reportPrivateUsage=false
"""The shipped data files (data/*.json) answer the same way when they are damaged, whoever reads them.

Damaged: not there, cut short by a download or a disk, a list where an object goes, or saved by an
editor with a byte order mark. The atlas (every map) can't be done without and says so; every other
reader carries on without its file and says so in the log - never an unexplained empty answer, and
never a different outcome from one file to the next."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from unclefarmer import applog, atlas, atlaslib, datafile, dungeons, gameids, knowledge, paths, travel
from unclefarmer.engine import beasts, bosses, combat, gathering, survey


class Reader(NamedTuple):
    file: str
    reset: Callable[[pytest.MonkeyPatch], None]      # forgets what the module has kept
    read: Callable[[], Any]                          # the answer it gives
    empty: Any                                       # ... without its file
    good: str                                        # a small file that is fine
    answer: Any                                      # ... and what it gives for that


def _clear(module: Any, *names: str) -> Callable[[pytest.MonkeyPatch], None]:
    def reset(m: pytest.MonkeyPatch) -> None:
        for n in names:
            m.setattr(module, n, None)
    return reset


def _forget_ids(m: pytest.MonkeyPatch) -> None:
    gameids.forget()


def _nothing_kept(m: pytest.MonkeyPatch) -> None:
    pass


READERS = {
    "farms": Reader("farms.json", _clear(atlas, "_farms"), atlas.farms, {}, '{"7": {"variants": {}}}', {7: {"variants": {}}}),
    "short loops": Reader("short_loops.json", _clear(atlas, "_short"), lambda: atlas.patrol_loop(7, "short"), None,
                          '{"7": {"loop": ["1|2", "3|4"]}}', [(1, 2), (3, 4)]),
    "safe zones": Reader("safe_zones.json", _clear(atlas, "_safe"), lambda: atlas.safe_zone_rows(7), [],
                         '{"7": [[1, 2, 3, 4, "town", "x"]]}', [[1, 2, 3, 4, "town", "x"]]),
    "map kinds": Reader("map_kinds.json", _clear(atlas, "_kinds"), lambda: atlas.kind(7), None,
                        '{"7": {"kind": "field"}}', "field"),
    "dungeons": Reader("dungeons.json", _clear(dungeons, "_d"), lambda: dungeons.data()["entrances"], [],
                       '{"entrances": [{"name": "a", "map": 1}], "not_found": []}', [{"name": "a", "map": 1}]),
    "skills": Reader("skills.json", _clear(combat, "_know"), combat.knowledge, {},
                     '{"classes": {"Mage": []}, "talents": {}}', {"Mage": []}),
    "talents": Reader("skills.json", _clear(combat, "_talents"), combat.talent_texts, {},
                      '{"classes": {}, "talents": {"Mage": [{"name": "t", "text": "x"}]}}', {"t": "x"}),
    "beasts": Reader("beasts.json", _clear(beasts, "_known"), beasts.known, {},
                     '{"beasts": {"Wolf": {"speed": 2}}}', {"Wolf": {"speed": 2}}),
    "gathering": Reader("gathering.json", _nothing_kept, lambda: gathering.known_places("mining"), [],
                        '{"places": [{"skill": "mining", "map": 1}]}', [{"skill": "mining", "map": 1, "source": "known"}]),
    "shop lists": Reader("shop_lists.json", _clear(knowledge, "_lists", "_lists_from"), knowledge.shop_lists, {},
                         '{"lists": {"grocer": {"Bread": 5}}}', {"grocer": {"bread": 5}}),
    "shop exceptions": Reader("shop_lists.json", _clear(knowledge, "_lacks", "_lacks_from"),
                              lambda: knowledge.listed_lacks(3, "Dani", "bread"), False,
                              '{"except": [{"map": 3, "npc": "Dani", "lacks": ["Bread"]}]}', True),
    "transports": Reader("transports.json", _clear(travel, "_transports"),
                         lambda: [(t["kind"], t["id"]) for t in travel.transports()], [],
                         '{"transports": [{"kind": "airship"}]}', [("airship", 0)]),
    "ids": Reader("ids.json", _forget_ids, lambda: gameids.name("items", 5), None,
                  '{"items": {"5": {"name": "Sword"}}}', "Sword"),
    "one-way walls": Reader("one_way_walls.json", _clear(atlaslib, "_one_way"), atlaslib.one_way_walls, {},
                            '{"maps": {"7": {"walls": [[1, 2, 3, 4, 5]], "blocked": []}}}',
                            {7: ([[1, 2, 3, 4, 5]], [])}),
}


QUIET = ("shop_lists.json", "ids.json", "transports.json")      # a folder may do without these


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[list[str]]:
    """The folder the data is read from (empty), and the lines said in the log."""
    atlas.maps()                                    # the real atlas is read first: its cache outlives this test's folder
    atlas.kind(1041)
    knowledge.data()
    lines: list[str] = []
    def write(line: str, level: str = "INFO") -> None:
        lines.append("%s %s" % (level, line))
    monkeypatch.setattr(applog, "write", write)
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    datafile.forget()
    yield lines
    datafile.forget()


def put(name: str, content: str | bytes) -> None:
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    with open(Path(paths.DATA) / name, "wb") as f:
        f.write(data)


def fresh(reader: Reader, monkeypatch: pytest.MonkeyPatch) -> Any:
    reader.reset(monkeypatch)
    return reader.read()


@pytest.mark.parametrize("name", READERS)
@pytest.mark.parametrize("damage", ['{"a": ', "[]", ""])
def test_a_damaged_file_gives_the_empty_answer_and_a_line_in_the_log(
        name: str, damage: str, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    reader = READERS[name]
    put(reader.file, damage)
    assert fresh(reader, monkeypatch) == reader.empty
    assert len(said) == 1 and said[0].startswith("WARNING data/%s " % reader.file) and "carrying on without it" in said[0]


@pytest.mark.parametrize("name", READERS)
def test_a_file_with_a_byte_order_mark_is_read(name: str, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    reader = READERS[name]
    put(reader.file, b"\xef\xbb\xbf" + reader.good.encode("utf-8"))
    assert fresh(reader, monkeypatch) == reader.answer
    assert said == []


@pytest.mark.parametrize("name", READERS)
def test_a_good_file_is_read(name: str, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    reader = READERS[name]
    put(reader.file, reader.good)
    assert fresh(reader, monkeypatch) == reader.answer
    assert said == []


@pytest.mark.parametrize("name", [n for n, r in READERS.items() if r.file not in QUIET])
def test_a_missing_file_is_said_too(name: str, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    reader = READERS[name]
    assert fresh(reader, monkeypatch) == reader.empty
    assert len(said) == 1 and "is missing" in said[0]


@pytest.mark.parametrize("name", [n for n, r in READERS.items() if r.file in QUIET])
def test_a_missing_file_where_a_folder_may_do_without_it_is_quiet(name: str, said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    reader = READERS[name]
    assert fresh(reader, monkeypatch) == reader.empty
    assert said == []


def test_the_same_fault_is_said_once_however_often_the_file_is_read(said: list[str]) -> None:
    put("gathering.json", "{")
    for _n in range(5):
        assert gathering.known_places("mining") == []
    assert len(said) == 1


def test_a_different_fault_in_the_same_file_is_said_again(said: list[str]) -> None:
    put("gathering.json", "{")
    assert gathering.known_places("mining") == []
    put("gathering.json", "[]")
    assert gathering.known_places("mining") == []
    assert len(said) == 2


def test_a_places_list_with_rows_that_are_not_rows_is_read_row_by_row(said: list[str]) -> None:
    put("gathering.json", '{"places": [7, null, {"skill": "mining", "map": 1}, "x"]}')
    assert gathering.known_places("mining") == [{"skill": "mining", "map": 1, "source": "known"}]
    put("gathering.json", '{"places": 5}')
    assert gathering.known_places("mining") == []


def test_a_skills_file_without_its_tables_is_empty_not_a_crash(said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    put("skills.json", '{"classes": []}')
    monkeypatch.setattr(combat, "_know", None)
    monkeypatch.setattr(combat, "_talents", None)
    assert combat.knowledge() == {} and combat.talent_texts() == {}
    put("skills.json", '{"talents": {"Mage": [5]}}')
    monkeypatch.setattr(combat, "_talents", None)
    assert combat.talent_texts() == {}


def test_a_map_kinds_file_with_rows_that_are_not_rows_keeps_the_good_ones(said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    put("map_kinds.json", '{"7": {"kind": "field"}, "8": 5, "9": {"name": "x"}, "x": {"kind": "test"}}')
    monkeypatch.setattr(atlas, "_kinds", None)
    assert atlas.kind(7) == "field" and atlas.kind(8) is None and atlas.kind(9) is None


# ---------------------------------------------------------------- the two the program can't do without
@pytest.mark.parametrize("content", [None, '{"maps": ', "[]", "{}", '{"maps": []}'])
def test_the_atlas_without_a_usable_file_stops_and_says_which(content: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(atlas, "_maps", None)
    if content is not None:
        put("atlas.json", content)
    with pytest.raises(datafile.DataFileError, match=r"data/atlas\.json"):
        atlas.maps()


def test_the_atlas_with_a_byte_order_mark_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(atlas, "_maps", None)
    put("atlas.json", b'\xef\xbb\xbf{"maps": {"7": {"name": "x"}}}')
    assert atlas.maps() == {7: {"name": "x"}}


@pytest.mark.parametrize("content", ['{"npcs": ', "[]"])
def test_a_damaged_knowledge_file_stops_and_says_which(content: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(knowledge, "_k", None)
    put("knowledge.json", content)
    with pytest.raises(datafile.DataFileError, match=r"data/knowledge\.json"):
        knowledge.data()


def test_a_knowledge_file_without_some_tables_has_them_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(knowledge, "_k", None)
    put("knowledge.json", '{"items": [{"name": "Bread"}]}')
    k = knowledge.data()
    assert k["npcs"] == [] and k["cities"] == [] and k["maps"] == [] and k["squares"] == {}
    assert knowledge.item("bread") == {"name": "Bread"}


def test_a_knowledge_folder_without_the_file_is_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    monkeypatch.setattr(knowledge, "_k", None)
    assert knowledge.data()["npcs"] == [] and knowledge.item("bread") is None


def test_the_error_is_a_value_error_with_the_cause_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "DATA", str(tmp_path))
    with pytest.raises(ValueError) as why:
        datafile.read("nothing.json")
    assert isinstance(why.value, datafile.DataFileError) and isinstance(why.value.__cause__, FileNotFoundError)
    put("list.json", "[1]")
    assert datafile.read("list.json", list) == [1]
    with pytest.raises(datafile.DataFileError, match="should hold an object"):
        datafile.read("list.json", dict)


# ---------------------------------------------------------------- readers that carry on without a word
def test_the_boss_list_is_read_with_a_byte_order_mark(said: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    put("bosses.json", b"\xef\xbb\xbf" + b'{"bosses": {"Big  Bear": 40}, "deaths": {}}')
    monkeypatch.setattr(bosses, "FILE", str(Path(paths.DATA) / "bosses.json"))
    monkeypatch.setattr(bosses, "_names", None)
    monkeypatch.setattr(bosses, "_deaths", None)
    assert bosses.names() == {"big bear": 40}
    assert bosses.deaths() == {}


def test_the_survey_hints_read_the_dungeon_and_transport_files_with_a_byte_order_mark(
        said: list[str], monkeypatch: pytest.MonkeyPatch, allow_ignored_failures: None) -> None:
    put("dungeons.json", b"\xef\xbb\xbf" + b'{"entrances": [{"map": 5, "at": [9, 10]}]}')
    put("transports.json", b"\xef\xbb\xbf" + b'{"transports": [{"map": 5, "at": [20, 21]}]}')
    def one_map() -> dict[int, dict[str, Any]]:
        return {5: {"towns": [], "w": 100, "h": 100}}

    def no_model(mid: int) -> Any:
        raise ValueError(mid)

    def no_npcs() -> dict[str, Any]:
        return {"npcs": []}
    monkeypatch.setattr(atlas, "maps", one_map)
    monkeypatch.setattr(atlas, "model", no_model)
    monkeypatch.setattr(knowledge, "data", no_npcs)
    assert survey.hints(5) == [(9, 10, 9, 10), (20, 21, 20, 21)]
