"""Reading how full a game's address space is: a program file that cannot be read says None."""

from __future__ import annotations

import os
import struct
from pathlib import Path

import pytest

from unclefarmer import gamemem


def test_large_address_aware_reads_the_flag_from_the_pe_header(tmp_path: Path) -> None:
    head = bytearray(512)
    struct.pack_into("<I", head, 0x3C, 128)
    struct.pack_into("<H", head, 128 + 22, 0x20)
    exe = tmp_path / "mw.exe"
    exe.write_bytes(bytes(head))
    assert gamemem.large_address_aware(str(exe))
    struct.pack_into("<H", head, 128 + 22, 0)
    exe.write_bytes(bytes(head))
    assert not gamemem.large_address_aware(str(exe))


def test_a_program_file_that_is_no_image_gives_no_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def broken(exe: str) -> bool:
        asked.append(exe)
        raise struct.error("unpack_from requires a buffer of at least 8 bytes")

    monkeypatch.setattr(gamemem, "large_address_aware", broken)
    assert gamemem.address_space(os.getpid()) is None
    assert asked, "the program file was never read"
