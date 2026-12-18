"""jsonio: JSON through the standard library, in the shape orjson used to give it. Text round trips,
two-space indent, compact lines, sorted keys, int keys, UTF-8 output, what orjson wrote by itself
(dataclasses, dates, Enums, UUIDs), the shipped data files, the file helpers and the atomic save."""

from __future__ import annotations

import os
from typing import Any, NoReturn

import pytest

from unclefarmer import jsonio
from pathlib import Path


def test_dumps_returns_text_and_loads_round_trips() -> None:
    out = jsonio.dumps({"a": 1, "b": [2, 3], "c": None})
    assert isinstance(out, str)
    assert jsonio.loads(out) == {"a": 1, "b": [2, 3], "c": None}


def test_loads_accepts_bytes_too() -> None:
    assert jsonio.loads(b'{"x": 1}') == {"x": 1}


def test_indent_writes_two_spaces() -> None:
    assert jsonio.dumps({"a": {"b": 1}}, indent=2) == '{\n  "a": {\n    "b": 1\n  }\n}'
    # orjson only offered two spaces: any truthy indent still gives the same output
    assert jsonio.dumps({"a": 1}, indent=1) == '{\n  "a": 1\n}'
    # ... and no indent stays compact, one line
    assert jsonio.dumps({"a": {"b": 1}}) == '{"a":{"b":1}}'


def test_sort_keys_orders_objects() -> None:
    assert jsonio.dumps({"b": 1, "a": 2}, sort_keys=True) == '{"a":2,"b":1}'
    assert jsonio.dumps({"b": 1, "a": 2}) == '{"b":1,"a":2}'      # insertion order otherwise


def test_non_string_keys_are_stringified() -> None:
    assert jsonio.dumps({1: "x"}) == '{"1":"x"}'
    assert jsonio.loads(jsonio.dumps({2: "y"})) == {"2": "y"}


def test_non_string_keys_with_sort_keys_are_written_too() -> None:
    # (orjson refused the two together; json writes them, sorted)
    assert jsonio.dumps({2: "y", 1: "x"}, sort_keys=True) == '{"1":"x","2":"y"}'


def test_utf8_is_kept_and_ensure_ascii_is_accepted() -> None:
    assert jsonio.dumps({"é": "ü"}) == '{"é":"ü"}'
    assert jsonio.dumps({"é": "ü"}, ensure_ascii=False) == '{"é":"ü"}'
    assert jsonio.dumps({"é": "ü"}, ensure_ascii=True) == '{"é":"ü"}'   # ignored: always UTF-8
    assert jsonio.loads(jsonio.dumps({"é": "ü"})) == {"é": "ü"}


def test_default_callback_is_passed_through() -> None:
    class Thing:
        pass

    assert jsonio.dumps({"c": Thing()}, default=lambda o: "X") == '{"c":"X"}'


def test_unsupported_type_raises_type_error() -> None:
    with pytest.raises(TypeError):
        jsonio.dumps({1, 2})


def test_load_and_dump_with_a_text_file(tmp_path: Path) -> None:
    p = tmp_path / "x.json"
    with open(p, "w", encoding="utf-8") as f:
        jsonio.dump({"a": 1, "b": "é"}, f, indent=2)
    text = p.read_text(encoding="utf-8")
    assert '\n  "a": 1' in text and "\n  \"b\": \"é\"" in text
    with open(p, encoding="utf-8") as f:
        assert jsonio.load(f) == {"a": 1, "b": "é"}


def test_load_surfaces_a_broken_file_as_value_error(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    with open(p, encoding="utf-8") as f:
        with pytest.raises(ValueError):
            jsonio.load(f)


def test_save_writes_the_new_contents_and_leaves_no_temp_file(tmp_path: Path) -> None:
    p = tmp_path / "settings.json"
    jsonio.save(str(p), {"a": 1}, indent=2)
    jsonio.save(str(p), {"a": 2, "b": "ü"}, indent=2)
    assert p.read_text(encoding="utf-8") == '{\n  "a": 2,\n  "b": "ü"\n}'
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_uses_a_fresh_temporary_name_for_every_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # the old writer used one fixed "<name>.tmp", so two writers (the GUI and a run) could race it
    p = tmp_path / "plan.json"
    used: list[str] = []
    real = os.replace

    def replace(src: str, dst: str) -> None:
        used.append(src)
        real(src, dst)

    monkeypatch.setattr(jsonio.os, "replace", replace)
    jsonio.save(str(p), {"n": 1})
    jsonio.save(str(p), {"n": 2})
    assert len(set(used)) == 2
    assert all(not os.path.exists(u) for u in used)


def test_a_failed_save_leaves_the_old_file_alone(tmp_path: Path) -> None:
    p = tmp_path / "settings.json"
    jsonio.save(str(p), {"a": 1})
    before = p.read_bytes()
    with pytest.raises(TypeError):
        jsonio.save(str(p), {"a": {1, 2}})      # json cannot serialize a set
    assert p.read_bytes() == before
    assert list(tmp_path.glob("*.tmp")) == []


def test_a_failed_replace_keeps_the_old_file_and_cleans_the_temp_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "script.mwf"
    jsonio.save_text(str(p), "say héllo\n")
    assert p.read_text(encoding="utf-8") == "say héllo\n"

    def boom(*_a: object, **_k: object) -> NoReturn:
        raise OSError("disk full")

    monkeypatch.setattr(jsonio.os, "replace", boom)
    with pytest.raises(OSError):
        jsonio.save_text(str(p), "new\n")
    assert p.read_text(encoding="utf-8") == "say héllo\n"
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_creates_a_missing_folder(tmp_path: Path) -> None:
    p = tmp_path / "profiles" / "Ann.json"
    jsonio.save(str(p), {"hp": 2})
    assert jsonio.loads(p.read_text(encoding="utf-8")) == {"hp": 2}


def test_plan_save_goes_through_the_atomic_writer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import paths
    from unclefarmer.engine import plan as plans

    monkeypatch.setattr(paths, "PLANS", str(tmp_path))
    plans.save(dict(plans.PLAN_DEFAULTS, name="Atomic"))
    assert jsonio.loads((tmp_path / "Atomic.json").read_text(encoding="utf-8"))["name"] == "Atomic"
    assert list(tmp_path.glob("*.tmp")) == []


def test_what_orjson_wrote_by_itself_is_written_the_same_way() -> None:
    """Dataclasses, dates and times, Enums and UUIDs: orjson wrote them with no default; a file saved
    again must keep its shape."""
    import dataclasses
    import datetime as dt
    import enum
    import uuid

    @dataclasses.dataclass
    class Spot:
        x: int
        name: str

    class Kind(enum.Enum):
        FISH = "fish"

    when = dt.datetime(2026, 12, 11, 6, 0, 8, tzinfo=dt.timezone.utc)
    assert jsonio.dumps(Spot(3, "lake")) == '{"x":3,"name":"lake"}'
    assert jsonio.dumps([when, when.date(), dt.time(6, 0)]) == '["2026-12-11T06:00:08+00:00","2026-12-11","06:00:00"]'
    assert jsonio.dumps({"k": Kind.FISH}) == '{"k":"fish"}'
    assert jsonio.dumps(uuid.UUID(int=1)) == '"00000000-0000-0000-0000-000000000001"'
    assert jsonio.dumps(Spot(1, "a"), default=lambda o: "never asked") == '{"x":1,"name":"a"}'
    with pytest.raises(TypeError):
        jsonio.dumps({1, 2})                         # neither json, orjson nor a default writes a set


def test_nan_and_infinities_are_written_as_null_as_orjson_wrote_them() -> None:
    """json would write NaN, which isn't JSON: an older Uncle Farmer (orjson) refuses a file holding it."""
    import dataclasses
    import json as std

    @dataclasses.dataclass
    class Rate:
        per_hour: float

    nan, inf = float("nan"), float("inf")
    assert jsonio.dumps({"a": nan, "b": [inf, -inf, 1.5], "c": (nan,)}) == '{"a":null,"b":[null,null,1.5],"c":[null]}'
    assert jsonio.dumps({"a": nan}, indent=2) == '{\n  "a": null\n}'
    assert jsonio.dumps(Rate(nan)) == '{"per_hour":null}'               # (inside what _native writes too)
    std.loads(jsonio.dumps({"x": [nan]}), parse_constant=lambda c: pytest.fail("not JSON: " + c))
    loop: list[Any] = []
    loop.append(loop)
    with pytest.raises(ValueError, match="Circular"):
        jsonio.dumps(loop)                                               # json's own error, not a retry


def test_every_shipped_data_file_reads_back_the_same() -> None:
    """The data survives the move from orjson: each file read, written and read again is the same."""
    from unclefarmer import paths

    for name in sorted(os.listdir(paths.DATA)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(paths.DATA, name), encoding="utf-8-sig") as f:
            obj = jsonio.loads(f.read())
        assert jsonio.loads(jsonio.dumps(obj)) == obj, name
        assert jsonio.loads(jsonio.dumps(obj, indent=2, sort_keys=True)) == obj, name


def test_a_build_keeps_the_folder_older_releases_require_or_is_stopped(tmp_path: Path) -> None:
    import build_exe
    from unclefarmer import updater

    folder = tmp_path / "built"
    folder.mkdir()
    with pytest.raises(SystemExit, match="orjson"):
        build_exe.verify(str(folder))
    build_exe.legacy_dirs(str(folder))
    assert (folder / "orjson" / "README.txt").read_text(encoding="utf-8") == updater.LEGACY_DIRS["orjson"]
    assert "orjson" not in updater.REQUIRED and "orjson" in updater.REPLACE      # (an old one's is replaced)


# ---------------------------------------------------------------- reading and changing an object file
def test_read_object_of_no_file_is_empty_and_of_a_list_or_broken_text_is_refused(tmp_path: Path) -> None:
    p = tmp_path / "notes.json"
    assert jsonio.read_object(str(p)) == {}
    p.write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError):
        jsonio.read_object(str(p))
    p.write_text('{"a": ', encoding="utf-8")
    with pytest.raises(ValueError):
        jsonio.read_object(str(p))
    assert jsonio.read_object_or_empty(str(p)) == {}
    p.write_bytes(b'\xef\xbb\xbf{"a": 1}')
    assert jsonio.read_object(str(p)) == {"a": 1}


def test_update_object_adds_to_what_is_there_and_leaves_a_file_alone_when_nothing_changes(tmp_path: Path) -> None:
    p = tmp_path / "notes.json"

    def add(key: str) -> Any:
        def change(got: dict[str, Any]) -> bool:
            got[key] = 1
            return True
        return change
    assert jsonio.update_object(str(p), add("a")) and jsonio.update_object(str(p), add("b"))
    assert jsonio.read_object(str(p)) == {"a": 1, "b": 1}
    before = p.stat().st_mtime_ns
    assert jsonio.update_object(str(p), lambda got: False) is False
    assert p.stat().st_mtime_ns == before


def test_update_object_keeps_a_broken_file_aside_and_never_writes_over_one_it_cannot_read(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "notes.json"
    p.write_text('{"a": ', encoding="utf-8")
    assert jsonio.update_object(str(p), lambda got: not got.update(b=1)) is True
    assert jsonio.read_object(str(p)) == {"b": 1}
    assert (tmp_path / "notes.json.corrupt").read_text(encoding="utf-8") == '{"a": '
    def held(*_a: object, **_k: object) -> NoReturn:
        raise PermissionError(13, "held")
    monkeypatch.setattr(jsonio, "read_text", held)
    with pytest.raises(OSError):
        jsonio.update_object(str(p), lambda got: not got.update(c=1))
    monkeypatch.undo()
    assert jsonio.read_object(str(p)) == {"b": 1}


def test_a_failed_update_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "notes.json"
    jsonio.save(str(p), {"a": 1})

    def boom(*_a: object, **_k: object) -> NoReturn:
        raise OSError("disk full")
    monkeypatch.setattr(jsonio.os, "replace", boom)
    with pytest.raises(OSError):
        jsonio.update_object(str(p), lambda got: not got.update(b=1))
    monkeypatch.undo()
    assert jsonio.read_object(str(p)) == {"a": 1}
