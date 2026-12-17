# pyright: reportPrivateUsage=false
"""Single instance: a named mutex allows only one Uncle Farmer per Windows session, and a second
launch finds the open window by its mark, whatever language its title is in."""

import ctypes
import sys
import uuid
from collections.abc import Iterator
from typing import Any

import pytest

from conftest import returning
from unclefarmer import instance

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")


def test_only_one_instance_can_hold_the_mutex() -> None:
    name = "Local\\UncleFarmerTest-" + uuid.uuid4().hex
    first, second = instance.InstanceLock(name), instance.InstanceLock(name)
    try:
        assert first.acquire()
        assert not second.acquire()
        first.release()
        assert second.acquire()
    finally:
        first.release()
        second.release()


@pytest.fixture
def window() -> Iterator[int]:
    """A real top-level window of this process (hidden, never shown), with a made-up title."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = (ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.DestroyWindow.argtypes = (ctypes.c_void_p,)
    hwnd = user32.CreateWindowExW(0, "STATIC", "Vieux Fermier " + uuid.uuid4().hex, 0x80000000,     # WS_POPUP
                                  0, 0, 10, 10, None, None, None, None)
    assert hwnd
    try:
        yield hwnd
    finally:
        user32.DestroyWindow(hwnd)


def test_a_second_launch_finds_the_marked_window_whatever_its_title(window: int) -> None:
    mark = "UncleFarmerTest." + uuid.uuid4().hex
    nowhere = "No such window " + uuid.uuid4().hex
    assert instance.find_existing(mark, nowhere) is None
    assert instance.mark_window(window, mark)
    assert instance.find_existing(mark, nowhere) == window


def test_an_unmarked_copy_is_still_found_by_its_title(window: int) -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowTextW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
    title = "Uncle Farmer test " + uuid.uuid4().hex
    user32.SetWindowTextW(window, title)
    assert instance.find_existing("UncleFarmerTest." + uuid.uuid4().hex, title) == window


def test_nothing_to_mark_and_nothing_found_is_no_error() -> None:
    assert not instance.mark_window(0)
    assert not instance.focus_existing("UncleFarmerTest." + uuid.uuid4().hex, "No such window " + uuid.uuid4().hex)


def test_a_window_with_the_title_of_another_program_is_not_taken_for_the_open_copy(window: int,
                                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    """A folder of the Explorer called "Uncle Farmer" has the title of an old copy's window."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetWindowTextW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p)
    title = "Uncle Farmer test " + uuid.uuid4().hex
    user32.SetWindowTextW(window, title)
    mark = "UncleFarmerTest." + uuid.uuid4().hex
    def explorer(_hwnd: int) -> str:
        return "explorer.exe"
    monkeypatch.setattr(instance, "_image_of", explorer, raising=False)
    assert instance.find_existing(mark, title) is None
    assert not instance.focus_existing(mark, title)
    assert instance.mark_window(window, mark)
    assert instance.find_existing(mark, title) == window          # its mark is enough, whoever owns it


def test_the_program_of_a_window_is_the_one_that_made_it(window: int) -> None:
    assert instance._image_of(window) == instance._own_image() != ""


# ------------------------------------------------------------ a window found and restored counts as brought forward
class FakeUser32:
    """What focus_existing asks Windows for, with the answer to SetForegroundWindow chosen."""

    def __init__(self, focus: bool) -> None:
        self.focus = focus
        self.calls: list[tuple[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        if name not in ("ShowWindow", "SetForegroundWindow", "FlashWindow"):
            raise AttributeError(name)
        return FakeCall(self, name)


class FakeCall:
    """One user32 function: it takes the argtypes focus_existing sets, and notes each call."""

    def __init__(self, owner: FakeUser32, name: str) -> None:
        self.owner, self.name = owner, name
        self.argtypes: Any = None

    def __call__(self, *args: Any) -> int:
        self.owner.calls.append((self.name, args))
        return int(self.owner.focus) if self.name == "SetForegroundWindow" else 1


def _with_window(monkeypatch: pytest.MonkeyPatch, focus: bool) -> FakeUser32:
    fake = FakeUser32(focus)
    def found(mark: str = instance.MARK, title: str = instance.TITLE) -> int:
        return 4242

    def dll(name: str, **kwargs: Any) -> FakeUser32:
        return fake
    monkeypatch.setattr(instance, "find_existing", found)
    monkeypatch.setattr(instance.ctypes, "WinDLL", dll, raising=False)
    return fake


def test_a_window_that_takes_the_focus_is_brought_forward(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _with_window(monkeypatch, True)
    assert instance.focus_existing()
    assert [name for name, _ in fake.calls] == ["ShowWindow", "SetForegroundWindow"]


def test_a_window_that_windows_will_not_focus_is_restored_and_flashed_and_counts_as_found(
        monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _with_window(monkeypatch, False)
    assert instance.focus_existing()          # no box for the player: the window is back
    assert [name for name, _ in fake.calls] == ["ShowWindow", "SetForegroundWindow", "FlashWindow"]
    assert fake.calls[0][1] == (4242, 9) and fake.calls[2][1] == (4242, True)


def test_no_window_at_all_is_still_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(instance, "find_existing", returning(None))
    assert not instance.focus_existing()
