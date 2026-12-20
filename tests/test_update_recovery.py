"""Real Windows/NTFS process-kill tests. No physical power-loss claims."""
from __future__ import annotations

import os
import stat
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import updater, update_recovery as recovery

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows/NTFS recovery integration")
ROOT = Path(__file__).resolve().parents[1]
# Kill the real interpreter, not Windows' venv redirector (which can leave its child alive).
PYTHON = getattr(sys, "_base_executable", sys.executable)
ENV = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
MESSAGE_FILE = "UF_BOOTSTRAP_MESSAGE_FILE"
BEEP_FILE = "UF_BOOTSTRAP_BEEP_FILE"
BEEP_MS = "UF_BOOTSTRAP_BEEP_MS"


@pytest.fixture(autouse=True)
def message_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Never a real message box under pytest: it would wait for someone to close it. Every test gets
    MESSAGE_FILE (bootstrap.exe writes the box's text there) and BEEP_FILE (a line per beep, no
    sound), and starting a bootstrap with an environment that lost either fails the test."""
    message = tmp_path / "bootstrap-message.txt"
    monkeypatch.setenv(MESSAGE_FILE, str(message))
    monkeypatch.setenv(BEEP_FILE, str(tmp_path / "bootstrap-beeps.txt"))
    monkeypatch.delenv(BEEP_MS, raising=False)
    real = subprocess.Popen

    def guarded(args: Any, *rest: Any, **options: Any) -> Any:
        program = str(args if isinstance(args, str) else args[0]).replace("\\", "/").rsplit("/", 1)[-1]
        env = options.get("env")
        given = os.environ if env is None else env
        if program.lower().startswith("bootst") and not (given.get(MESSAGE_FILE) and given.get(BEEP_FILE)):
            pytest.fail("bootstrap.exe would be started without %s and %s: a real message box or sound"
                        % (MESSAGE_FILE, BEEP_FILE))
        return real(args, *rest, **options)

    monkeypatch.setattr(subprocess, "Popen", guarded)
    return message


def said(message: Path) -> str:
    """The text of the box bootstrap.exe would have shown."""
    return message.read_bytes().decode("utf-16-le")


def release(folder: Path, version: str, marker: bytes) -> Path:
    for pattern in updater.REQUIRED:
        path = folder / pattern.replace("*", "314")
        if pattern in updater.RUNTIME_DIRS:
            path /= "__init__.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(marker)
    for name, note in updater.LEGACY_DIRS.items():
        (folder / name).mkdir(parents=True, exist_ok=True)
        (folder / name / "README.txt").write_text(note, encoding="utf-8")
    updater.write_build(str(folder), version, "master")
    return folder


def contents(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
            and p.relative_to(folder).parts[0] not in (recovery.HERE, "update", "logs")}


@pytest.fixture
def trees(tmp_path: Path) -> tuple[Path, Path]:
    recovery.ntfs(str(tmp_path))  # Assert the real integration volume, not a mocked filesystem.
    app = release(tmp_path / "app", "0.4.0", b"old")
    source = release(tmp_path / "release", "0.5.0", b"new")
    (app / "settings.json").write_bytes(b"private settings")
    (app / "agent/run").mkdir()
    (app / "agent/run/port").write_bytes(b"private agent state")
    (app / "data/game_texts.json").write_bytes(b"private learned data")
    return app, source


WORKER = r'''
import io, os, sys, time, zipfile
from pathlib import Path
from unclefarmer import updater as u, update_recovery as r
app, source, boundary, ready, action = sys.argv[1:]
u.paths.APP = app
u.UPDATE = os.path.join(app, "update")
u.NEW = os.path.join(u.UPDATE, "new")
u.RESULT = os.path.join(u.UPDATE, "result.json")
def checkpoint(event):
    if event == boundary or boundary.endswith(":*") and event.startswith(boundary[:-1]):
        Path(ready).write_text(event)
        while True: time.sleep(.01)
r.checkpoint = checkpoint
if action == "recover":
    r.recover(app)
elif action in ("download", "extract"):
    u.frozen = lambda: True
    if action == "download":
        class Response(io.BytesIO):
            headers = {"Content-Length": "6"}
        u._open = lambda *args: Response(b"abcdef")
        u.download(dict(asset="test.zip", version="0.5.0", size=6, sha256="", url="https://unused", tag=None, notes=""))
    else:
        archive = os.path.join(app, "archive.zip")
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Uncle Farmer/UncleFarmer.exe", b"new")
        u.unpack(archive)
else:
    if action == "rollback":
        original = u._rename_entry
        def fail(source, target, *args, **kwargs):
            if target == os.path.join(app, "build.json") and not kwargs.get("rollback"):
                raise OSError("induced failure before metadata publication")
            return original(source, target, *args, **kwargs)
        u._rename_entry = fail
    u.apply(app, source, print)
'''


def interrupt(app: Path, source: Path, boundary: str, action: str = "apply") -> None:
    ready = app.parent / ("ready-" + str(time.time_ns()))
    with subprocess.Popen([PYTHON, "-c", WORKER, str(app), str(source), boundary, str(ready), action],
                          cwd=ROOT, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        deadline = time.monotonic() + 90
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(.02)
        if not ready.exists():
            process.kill()
            output, error = process.communicate()
            pytest.fail("operation not reached: " + boundary + "\n" + (output + error).decode(errors="replace"))
        # Real TerminateProcess on Windows: no Python exception/finally executes.
        process.terminate()
        process.wait(timeout=10)
        assert process.returncode != 0


def fresh_recovery(app: Path, success: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run([PYTHON, "-c",
                             "import sys; from unclefarmer import update_recovery as r; "
                             "assert 'wx' not in sys.modules and 'orjson' not in sys.modules; "
                             "print(r.recover(sys.argv[1]))", str(app)], cwd=ROOT, env=ENV,
                            capture_output=True, text=True, timeout=30)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result


@pytest.mark.parametrize("boundary,action,new", [
    ("download-chunk", "download", False),
    ("extraction-file", "extract", False),
    ("staging-file", "apply", False),
    ("journal-created", "apply", False),
    ("backup-copied:*", "apply", False),
    ("original-retired:*", "apply", False),
    ("replace-intent:*", "apply", False),
    ("replacement-moved:*", "apply", False),
    ("replacement-moved:numpy", "apply", False),
    ("replacement-moved:UncleFarmer.exe", "apply", False),
    ("replace-intent:build.json", "apply", False),
    ("cleanup-started", "apply", True),
    ("cleanup-removed:*", "apply", True),
    ("rollback-prepared:build.json", "rollback", False),
    ("installation-verified", "apply", True),
    ("committed", "apply", True),
])
def test_termination_then_fresh_recovery(trees: tuple[Path, Path], boundary: str, action: str, new: bool) -> None:
    app, source = trees
    old = contents(app)
    expected = contents(source) if new else old.copy()
    if new:
        for name in (updater.BOOTSTRAP, "settings.json", "agent/run/port", "data/game_texts.json"):
            expected[name] = old[name]
    interrupt(app, source, boundary, action)
    # The extraction test archive is input, not an installed application entry.
    (app / "archive.zip").unlink(missing_ok=True)
    fresh_recovery(app)
    assert contents(app) == expected
    assert not list((app / "update").glob("*.part"))
    fresh_recovery(app)  # Idempotent after successful recovery/commit and cleanup.
    assert contents(app) == expected


def test_recovery_itself_can_be_terminated_and_restarted(trees: tuple[Path, Path]) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "replacement-moved:numpy")
    interrupt(app, source, "rollback-restored:*", "recover")
    fresh_recovery(app)
    assert contents(app) == old


@pytest.mark.parametrize("copies", [1, 2, 3])
def test_corrupted_journal_falls_back_or_stops_without_writes(trees: tuple[Path, Path], copies: int) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "replacement-moved:numpy")
    (app / recovery.HERE / recovery.JOURNAL).write_text("{torn")
    if copies >= 2:
        (app / recovery.HERE / (recovery.JOURNAL + ".prev")).write_text("{also torn")
    if copies == 3:
        (plan,) = (app / recovery.HERE).glob("*/plan.json")
        plan.write_text("{torn plan")
        before = contents(app)
        fresh_recovery(app, False)
        assert contents(app) == before
    else:
        fresh_recovery(app)
        assert contents(app) == old


@pytest.mark.parametrize("original_missing", [False, True])
def test_missing_backup_uses_retired_original_or_stops_safely(
        trees: tuple[Path, Path], original_missing: bool) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "original-retired:numpy")
    record = recovery.load(str(app))
    assert record is not None
    (Path(record["backup"]) / "numpy/__init__.py").unlink()
    if original_missing:
        (Path(record["backup"]).parent / "retired/numpy/__init__.py").unlink()
        before = contents(app)
        fresh_recovery(app, False)
        assert contents(app) == before
    else:
        fresh_recovery(app)
        assert contents(app) == old


def test_corrupted_replacement_is_retained_and_verified_old_version_restored(trees: tuple[Path, Path]) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "replacement-moved:numpy")
    (app / "numpy/__init__.py").write_bytes(b"torn replacement or external edit")
    fresh_recovery(app)
    assert contents(app) == old
    (retained,) = (app / recovery.HERE).glob("retained-*/numpy/__init__.py")
    assert retained.read_bytes() == b"torn replacement or external edit"


def test_journal_cannot_redirect_recovery_into_user_files(trees: tuple[Path, Path]) -> None:
    app, source = trees
    interrupt(app, source, "replacement-moved:numpy")
    record = recovery.load(str(app))
    assert record is not None
    record["entries"][0]["name"] = "settings.json"
    for suffix in ("", ".prev"):
        recovery.atomic(str(app / recovery.HERE / (recovery.JOURNAL + suffix)), record, str(app))
    (plan,) = (app / recovery.HERE).glob("*/plan.json")
    recovery.atomic(str(plan), record, str(app))
    before = contents(app)
    fresh_recovery(app, False)
    assert contents(app) == before


def test_journal_cannot_change_nested_keep_in_data(trees: tuple[Path, Path]) -> None:
    app, source = trees
    interrupt(app, source, "replacement-moved:numpy")
    record = recovery.load(str(app))
    assert record is not None
    agent = next(e for e in record["entries"] if e["name"] == "agent")
    agent["new"]["run/port"] = "0" * 64
    for path in [app / recovery.HERE / recovery.JOURNAL,
                 app / recovery.HERE / (recovery.JOURNAL + ".prev"),
                 Path(record["backup"]).parent / "plan.json"]:
        recovery.atomic(str(path), record, str(app))
    before = contents(app)
    fresh_recovery(app, False)
    assert contents(app) == before


def test_live_owner_prevents_early_artifact_cleanup(trees: tuple[Path, Path]) -> None:
    app, _ = trees
    with recovery.locked(str(app)):
        recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    (app / "update").mkdir()
    part = app / "update/download.part"
    part.write_bytes(b"working")
    fresh_recovery(app, False)
    assert part.read_bytes() == b"working"


def test_ntfs_same_volume_type_change_and_locked_handle(trees: tuple[Path, Path]) -> None:
    app, _ = trees
    source, target = app / "held", app / "moved"
    source.write_bytes(b"old")
    with open(source, "rb"):
        with pytest.raises(PermissionError):
            recovery.move(str(source), str(target))
    recovery.rename(str(source), str(target))
    assert target.read_bytes() == b"old"


def test_recovery_directory_junction_is_rejected(trees: tuple[Path, Path], tmp_path: Path) -> None:
    from test_updater import junction
    app, _ = trees
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_bytes(b"private")
    junction(app / recovery.HERE, outside)
    fresh_recovery(app, False)
    assert (outside / "keep").read_bytes() == b"private"


@pytest.mark.parametrize("directory_first", [True, False])
def test_interrupted_type_change_is_recovered(trees: tuple[Path, Path], directory_first: bool) -> None:
    app, source = trees
    old, new = app / "changed", source / "changed"
    directory, file = (old, new) if directory_first else (new, old)
    directory.mkdir()
    (directory / "item").write_bytes(b"nested")
    file.write_bytes(b"plain")
    expected = contents(app)
    interrupt(app, source, "replacement-moved:changed")
    fresh_recovery(app)
    assert contents(app) == expected


def test_missing_journals_recover_from_immutable_backup_plan(trees: tuple[Path, Path]) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "replacement-moved:numpy")
    for suffix in ("", ".prev"):
        (app / recovery.HERE / (recovery.JOURNAL + suffix)).unlink()
    fresh_recovery(app)
    assert contents(app) == old


def test_verified_installation_starts_even_if_backup_cleanup_is_locked(trees: tuple[Path, Path]) -> None:
    app, source = trees
    interrupt(app, source, "cleanup-started")
    record = recovery.load(str(app))
    assert record is not None
    held = Path(record["backup"]) / recovery.PAYLOAD
    with open(held, "rb"):
        fresh_recovery(app)
        assert held.exists()
        assert "cleanup deferred" in (app / recovery.HERE / "recovery.log").read_text().lower()
    fresh_recovery(app)
    assert not Path(record["backup"]).exists()


def test_reused_pid_does_not_look_like_a_live_transaction_owner(trees: tuple[Path, Path]) -> None:
    app, _ = trees
    with recovery.locked(str(app)):
        record = recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
        record["owner_stamp"] -= 1
        recovery.save(str(app), record, "DOWNLOADING", "simulate-reused-pid")
    fresh_recovery(app)


def test_recovery_accepts_windows_path_case_variation(trees: tuple[Path, Path]) -> None:
    app, source = trees
    old = contents(app)
    interrupt(app, source, "replacement-moved:numpy")
    fresh_recovery(Path(str(app).swapcase()))
    assert contents(app) == old


def test_readonly_original_aborts_without_changing_the_installed_tree(trees: tuple[Path, Path]) -> None:
    app, source = trees
    old = contents(app)
    protected = app / "python3314.dll"
    os.chmod(protected, stat.S_IREAD)
    try:
        with pytest.raises((OSError, updater.UpdateError)):
            updater.apply(str(app), str(source), lambda message: None)
        assert contents(app) == old
    finally:
        os.chmod(protected, stat.S_IREAD | stat.S_IWRITE)


def test_preexisting_temp_hardlink_cannot_redirect_a_journal_write(trees: tuple[Path, Path], tmp_path: Path) -> None:
    app, _ = trees
    outside = tmp_path / "private"
    outside.write_bytes(b"do not truncate")
    root = app / recovery.HERE
    root.mkdir()
    os.link(outside, root / (recovery.JOURNAL + ".tmp"))
    with recovery.locked(str(app)):
        recovery.begin(str(app), "0.4.0", "0.5.0")
    assert outside.read_bytes() == b"do not truncate"


def test_uninspectable_journal_parent_is_never_written(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    app, _ = trees
    parent = app / recovery.HERE
    parent.mkdir()
    original = os.lstat
    def denied(path: str | os.PathLike[str], *args: object, **kwargs: object) -> os.stat_result:
        if Path(path) == parent:
            raise PermissionError("journal directory cannot be inspected")
        return original(path)
    monkeypatch.setattr(recovery.os, "lstat", denied)
    with pytest.raises(PermissionError, match="cannot be inspected"):
        recovery.atomic(str(parent / recovery.JOURNAL), {"unused": True}, str(app))
    assert list(parent.iterdir()) == []


def test_failed_staged_copier_keeps_a_known_working_old_rescue_runtime(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil
    app, source = trees
    stage = app / "update/new/release"
    shutil.copytree(source, stage)
    monkeypatch.setattr(updater, "frozen", lambda: True)
    monkeypatch.setattr(updater.paths, "APP", str(app))
    monkeypatch.setattr(updater, "UPDATE", str(app / "update"))
    monkeypatch.setattr(updater, "NEW", str(app / "update/new"))
    def failed(*args: object, **kwargs: object) -> None:
        raise OSError("staged loader failed")
    monkeypatch.setattr(updater.subprocess, "Popen", failed)
    with pytest.raises(OSError, match="staged loader failed"):
        updater.start_apply(str(stage), "0.5.0")
    assert (app / recovery.HERE / "runtime" / recovery.PAYLOAD).read_bytes() == b"old"
    assert (app / recovery.PAYLOAD).read_bytes() == b"old"


def test_recovery_dispatch_precedes_application_initialization(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import __main__ as entry
    app, _ = trees
    calls: list[str] = []
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--recover-update", str(app)])
    monkeypatch.setattr(sys, "executable", str(app / recovery.HERE / "runtime" / recovery.PAYLOAD))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    def recovered(path: str) -> str:
        calls.append(path)
        return "COMMITTED"
    monkeypatch.setattr(recovery, "recover", recovered)
    entry.main()
    assert calls == [str(app)]


def test_source_recovery_entry_cannot_select_an_arbitrary_destination(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import __main__ as entry
    app, _ = trees
    before = contents(app)
    monkeypatch.setattr(sys, "argv", ["python", "--recover-update", str(app)])
    with pytest.raises(SystemExit) as error:
        entry.main()
    assert error.value.code == 1
    assert contents(app) == before
    assert not (app / recovery.HERE).exists()


@pytest.fixture(scope="module")
def native_programs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """The real bootstrap.exe and a stub that stands in for UncleFarmer.exe in all three roles:
    the app (writes payload-started with its arguments), the rescue runtime (--recover-update) and
    the update copier (--apply-update: writes copier-args.txt and copier-pid.txt beside itself).
    With --sleep it only stays running. Its environment variables:
    UF_TEST_COPIER_MS and UF_TEST_RECOVERY_MS (how long the copier and the rescue runtime work),
    UF_TEST_COPIER_WINDOW (the copier shows a window meanwhile, off the screen and never activated),
    UF_TEST_COPIER_SLEEP (the copier stays running), UF_TEST_COPIER_WAIT (the copier waits for a
    copier-go file beside itself), UF_TEST_COPIER_EXIT and UF_TEST_RECOVERY_EXIT (the exit code of the
    copier and of the rescue runtime, decimal or 0x...)."""
    import build_exe
    from build_native import compiler
    if compiler() is None:
        # CI has a compiler and must fail without one, not skip these tests silently
        if os.environ.get("CI"):
            pytest.fail("a C compiler is required for the native bootstrap tests")
        pytest.skip("no C compiler on this PC: the native bootstrap tests run in CI")
    folder = tmp_path_factory.mktemp("native-recovery")
    build_exe.build_bootstrap(str(folder))
    stub = folder / "stub.c"
    stub.write_text(r'''
#include <windows.h>
#include <wchar.h>
#include <stdio.h>
#include <stdlib.h>
static DWORD number(const wchar_t *name) {
    wchar_t value[32];
    DWORD length = GetEnvironmentVariableW(name, value, 32);
    return length && length < 32 ? (DWORD)wcstoul(value, NULL, 0) : 0;
}
static int note(const wchar_t *name, const wchar_t *text) {
    HANDLE file = CreateFileW(name, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return 0;
    DWORD written;
    WriteFile(file, text, (DWORD)(wcslen(text) * sizeof(wchar_t)), &written, NULL);
    CloseHandle(file);
    return 1;
}
int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, LPWSTR args, int show) {
    (void)a; (void)b; (void)show;
    int recovery = wcsstr(args, L"--recover-update") != NULL;
    wchar_t marker[32768];
    wchar_t value[2];
    if (wcsstr(args, L"--sleep") != NULL) { Sleep(60000); return 0; }
    if (wcsstr(args, L"--apply-update") != NULL) {
        wchar_t pid[32];
        swprintf(pid, 32, L"%lu", (unsigned long)GetCurrentProcessId());
        if (!note(L"copier-pid.txt", pid) || !note(L"copier-args.txt", args)) return 48;
        if (GetEnvironmentVariableW(L"UF_TEST_COPIER_SLEEP", value, 2)) Sleep(60000);
        if (GetEnvironmentVariableW(L"UF_TEST_COPIER_WAIT", value, 2)) {
            for (int i = 0; i < 1200 && GetFileAttributesW(L"copier-go") == INVALID_FILE_ATTRIBUTES; ++i)
                Sleep(50);
        }
        if (GetEnvironmentVariableW(L"UF_TEST_COPIER_WINDOW", value, 2)) {
            HWND window = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"STATIC", L"", WS_POPUP,
                                          -32000, -32000, 1, 1, NULL, NULL, NULL, NULL);
            if (!window) return 49;
            ShowWindow(window, SW_SHOWNOACTIVATE);
        }
        Sleep(number(L"UF_TEST_COPIER_MS"));
        return (int)number(L"UF_TEST_COPIER_EXIT");
    }
    if (recovery) Sleep(number(L"UF_TEST_RECOVERY_MS"));
    if (recovery && number(L"UF_TEST_RECOVERY_EXIT")) return (int)number(L"UF_TEST_RECOVERY_EXIT");
    if (!recovery && GetEnvironmentVariableW(L"UF_TEST_REQUIRE_RECOVERY", value, 2) &&
        GetFileAttributesW(L"recovery-started") == INVALID_FILE_ATTRIBUTES) return 44;
    const wchar_t *name = L"payload-started";
    if (recovery) {
        wchar_t *begin = wcschr(args, L'"');
        if (!begin) return 45;
        wcscpy(marker, begin + 1);
        wchar_t *end = wcschr(marker, L'"');
        if (!end) return 46;
        *end = 0;
        wcscat(marker, L"\\recovery-started");
        name = marker;
    }
    if (!note(name, recovery ? L"" : args)) return 43;
    if (recovery && !note(L"rescue-working-directory", L"")) return 47;
    return 0;
}
''', encoding="utf-8")
    command = compiler()
    assert command is not None
    env = dict(os.environ)
    if os.path.isabs(command[0]):
        env["PATH"] = os.path.dirname(command[0]) + os.pathsep + env.get("PATH", "")
    subprocess.run(command + ["-municode", "-mwindows", str(stub), "-o", str(folder / "stub.exe")], check=True, env=env)
    return folder / updater.BOOTSTRAP, folder / "stub.exe"


def installed(native_programs: tuple[Path, Path], app: Path) -> Path:
    """bootstrap.exe and the stub app (UncleFarmer.exe) in app; returns the bootstrap."""
    import shutil
    bootstrap, stub = native_programs
    shutil.copy2(bootstrap, app / updater.BOOTSTRAP)
    shutil.copy2(stub, app / recovery.PAYLOAD)
    return app / updater.BOOTSTRAP


def started(path: Path, seconds: float = 15) -> str | None:
    """The app stub's arguments once it has started (bootstrap.exe does not wait for it), else None."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            return path.read_bytes().decode("utf-16-le")
        except OSError:
            time.sleep(.05)
    return None


def test_the_bootstrap_imports_no_application_runtime(native_programs: tuple[Path, Path]) -> None:
    bootstrap, _ = native_programs
    data = bootstrap.read_bytes()
    assert updater.BOOTSTRAP_MARKER in data and len(data) < updater.BOOTSTRAP_MOST
    assert updater.bootstrap_revision(str(bootstrap)) == updater.BOOTSTRAP_REVISION
    for dll in (b"python3", b"wxbase", b"wxmsw"):
        assert dll not in data.lower()


@pytest.mark.parametrize("code", [1, updater.RESTART_WITHHELD, 0xC0000005])
def test_the_stub_exits_with_the_code_it_is_given(
        native_programs: tuple[Path, Path], tmp_path: Path, code: int) -> None:
    """The bench itself: a crashed copier or rescue runtime is played by a numeric exit code."""
    stub = native_programs[1]
    env = dict(os.environ, UF_TEST_COPIER_EXIT=hex(code), UF_TEST_RECOVERY_EXIT=str(code))
    for role in ("--apply-update", '--recover-update "%s"' % tmp_path):
        assert subprocess.run('"%s" %s' % (stub, role), cwd=tmp_path, env=env, timeout=15).returncode == code


@pytest.mark.parametrize("pending,failed", [(False, False), (True, False), (True, True)])
def test_native_bootstrap_recovers_before_loading_any_application_runtime(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, pending: bool,
        failed: bool) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    # A corrupt application Python DLL cannot stop the independent native bootstrap/helper.
    (tmp_path / "python314.dll").write_bytes(b"corrupt application DLL")
    runtime = tmp_path / recovery.HERE / "runtime"
    if pending:
        runtime.mkdir(parents=True)
        shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
        (runtime.parent / recovery.JOURNAL).write_text("pending")
    env = dict(os.environ)
    if failed:
        env["UF_TEST_RECOVERY_EXIT"] = "42"
    if pending:
        env["UF_TEST_REQUIRE_RECOVERY"] = "1"
    result = subprocess.run([str(bootstrap), "--some-option"], cwd=tmp_path, env=env, timeout=15)
    assert result.returncode == (42 if failed else 0)
    assert (tmp_path / "recovery-started").exists() == (pending and not failed)
    args = started(tmp_path / "payload-started", 0 if failed else 15)
    assert (args is not None) == (not failed)
    if args is not None:
        # arguments pass through; --recovered tells the app not to hand the update back again
        assert args == ("--recovered --some-option" if pending else "--some-option")
    if failed:
        (error_log,) = (tmp_path / recovery.HERE).glob("bootstrap-error-*.txt")
        assert "42" in error_log.read_text()
        text = said(message_file)
        assert str(tmp_path) in text and "Code: 42" in text and "Uncle Farmer was not started." in text
        assert "do not delete them" in text
        # both languages, the French one with its accents whichever compiler built it
        assert "Uncle Farmer n'a pas été lancé." in text and "La réparation de la mise à jour" in text
        assert "conservés : ne les supprimez pas." in text and "Dossier : " in text
    else:
        assert not message_file.exists()
    if pending and not failed:
        assert (runtime / "rescue-working-directory").exists()
        assert not (tmp_path / "rescue-working-directory").exists()


def test_native_bootstrap_checks_armed_marker_when_journals_are_missing(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    runtime = tmp_path / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
    (runtime.parent / "armed").write_bytes(b"armed")
    result = subprocess.run([str(bootstrap)], cwd=tmp_path,
                            env=dict(os.environ, UF_TEST_REQUIRE_RECOVERY="1"), timeout=15)
    assert result.returncode == 0
    assert (tmp_path / "recovery-started").exists()
    assert started(tmp_path / "payload-started") is not None


def junction(link: Path, target: Path) -> None:
    """A directory junction: no administrator rights needed, unlike a symbolic link."""
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, timeout=15)
    if done.returncode:
        pytest.skip("this PC cannot create a junction")


@pytest.mark.parametrize("unwritable", ["a file", "a junction"])
def test_the_bootstrap_says_what_failed_even_when_it_cannot_note_it(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, unwritable: str) -> None:
    app = tmp_path / "app"
    app.mkdir()
    bootstrap = installed(native_programs, app)
    if unwritable == "a file":
        (app / recovery.HERE).write_bytes(b"not a folder")
    else:
        (tmp_path / "elsewhere").mkdir()
        junction(app / recovery.HERE, tmp_path / "elsewhere")
    result = subprocess.run([str(bootstrap), "--relaunch", "x"], cwd=app, timeout=15)
    assert result.returncode != 0
    assert "The process to wait for did not end." in said(message_file) and str(app) in said(message_file)
    assert not list(tmp_path.rglob("bootstrap-error-*.txt"))
    assert started(app / "payload-started", 0.5) is None


def test_the_bootstrap_says_that_a_linked_folder_cannot_be_used(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    app = tmp_path / "app"
    app.mkdir()
    installed(native_programs, app)
    junction(tmp_path / "linked", app)
    result = subprocess.run([str(tmp_path / "linked" / updater.BOOTSTRAP)], cwd=tmp_path, timeout=15)
    assert result.returncode != 0
    assert "link or junction" in said(message_file) and str(tmp_path / "linked") in said(message_file)
    assert started(app / "payload-started", 0.5) is None


@pytest.mark.parametrize("mode", ["start", "relaunch", "update"])
def test_a_link_above_the_installation_is_accepted_by_the_bootstrap_as_by_the_app(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, mode: str) -> None:
    """C:\\Games leading to another disk is the player's own business, for both path checks."""
    app = tmp_path / "real" / "app"
    app.mkdir(parents=True)
    installed(native_programs, app)
    copier = staged_copier(native_programs, app)
    junction(tmp_path / "link", tmp_path / "real")
    linked = tmp_path / "link" / "app"
    recovery.safe(str(linked / updater.BOOTSTRAP), str(linked))
    command = [str(linked / updater.BOOTSTRAP)]
    if mode == "relaunch":
        command += ["--relaunch", "4242"]
    elif mode == "update":
        command += ["--update", str(linked / copier.relative_to(app)), "4242", "0.5.0", "ab" * 16]
    result = subprocess.run(command, cwd=tmp_path, timeout=30)
    assert result.returncode == 0
    assert started(app / "payload-started") is not None
    assert bool(list(app.rglob("copier-args.txt"))) == (mode == "update")
    assert not message_file.exists()


def test_a_linked_staging_folder_runs_no_copier(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    app, outside = tmp_path / "app", tmp_path / "outside"
    (app / "update").mkdir(parents=True)
    (outside / "Uncle Farmer").mkdir(parents=True)
    bootstrap = installed(native_programs, app)
    (outside / "Uncle Farmer" / recovery.PAYLOAD).write_bytes(native_programs[1].read_bytes())
    junction(app / "update" / "new", outside)
    copier = app / "update" / "new" / "Uncle Farmer" / recovery.PAYLOAD
    with old_app(running=False) as pid:
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=app, timeout=30)
    assert result.returncode == 0
    assert not list(tmp_path.rglob("copier-args.txt"))
    # treated as a copier that could not run: the installed app is started again and told why
    assert started(app / "payload-started") == ""
    (note,) = updater.take_bootstrap_errors(str(app))
    assert note.startswith("The update copier stopped unexpectedly (code ")


def test_a_linked_recovery_folder_runs_nothing_from_it_and_writes_nothing_there(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    import shutil
    app, outside = tmp_path / "app", tmp_path / "outside"
    app.mkdir()
    (outside / "runtime").mkdir(parents=True)
    bootstrap = installed(native_programs, app)
    shutil.copy2(native_programs[1], outside / "runtime" / recovery.PAYLOAD)
    (outside / "armed").write_bytes(b"armed")
    junction(app / recovery.HERE, outside)
    result = subprocess.run([str(bootstrap)], cwd=app, timeout=15)
    assert result.returncode == 0
    # the app judges for itself, and its own path check refuses the linked folder
    assert started(app / "payload-started") == "--recovered "
    assert not (app / "recovery-started").exists()
    assert sorted(p.name for p in outside.iterdir()) == ["armed", "runtime"]
    assert not message_file.exists()


def test_the_bootstrap_names_a_folder_outside_ascii_in_its_message(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    app = tmp_path / "Uncle Farmer é日本"
    app.mkdir()
    bootstrap = installed(native_programs, app)
    result = subprocess.run([str(bootstrap), "--relaunch", "x"], cwd=app, timeout=15)
    assert result.returncode != 0
    assert "Folder: %s\r\n" % app in said(message_file)
    assert list((app / recovery.HERE).glob("bootstrap-error-*.txt"))


def test_the_bootstrap_is_a_window_program_with_both_markers(native_programs: tuple[Path, Path]) -> None:
    data = native_programs[0].read_bytes()
    header = int.from_bytes(data[0x3C:0x40], "little")
    assert data[header:header + 4] == b"PE\0\0"
    # IMAGE_OPTIONAL_HEADER.Subsystem, after the signature (4) and the file header (20): 2 is a window
    assert int.from_bytes(data[header + 24 + 68:header + 24 + 70], "little") == 2
    assert updater.BOOTSTRAP_MARKER in data
    assert updater.BOOTSTRAP_REVISION_MARKER + str(updater.BOOTSTRAP_REVISION).encode() in data


def test_no_test_starts_a_bootstrap_that_could_open_a_real_box(tmp_path: Path) -> None:
    with pytest.raises(pytest.fail.Exception):
        subprocess.Popen([str(tmp_path / updater.BOOTSTRAP)], env={})


@contextmanager
def locked(path: Path) -> Generator[None]:
    """Held open without sharing, as a scanner holds a new program: Windows cannot start it."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)   # GENERIC_READ, OPEN_EXISTING
    assert handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    try:
        yield
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(handle))


NOT_STARTED = "bootstrap-recovery-not-started.txt"


@pytest.mark.parametrize("helper", ["missing, armed", "missing, pending", "locked", "a folder"])
def test_a_rescue_runtime_that_cannot_start_does_not_keep_the_app_closed(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, helper: str) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    runtime = tmp_path / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    if helper == "missing, armed":
        (runtime.parent / "armed").write_bytes(b"armed")
    else:
        (runtime.parent / recovery.JOURNAL).write_text("pending")
    hold: AbstractContextManager[None] = nullcontext()
    if helper == "locked":
        shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
        hold = locked(runtime / recovery.PAYLOAD)
    elif helper == "a folder":
        (runtime / recovery.PAYLOAD).mkdir()
    with hold:
        result = subprocess.run([str(bootstrap), "--some-option"], cwd=tmp_path, timeout=15)
    assert result.returncode == 0
    # the app is told not to hand the update back: it reads the journal and decides
    assert started(tmp_path / "payload-started") == "--recovered --some-option"
    assert not (tmp_path / "recovery-started").exists()
    assert "could not be started" in (runtime.parent / NOT_STARTED).read_text()
    # no box, and nothing for the app to report at its every start
    assert not message_file.exists()
    assert updater.take_bootstrap_errors(str(tmp_path)) == []
    assert (runtime.parent / NOT_STARTED).exists()


def test_the_bootstrap_speaks_when_the_app_cannot_start_either(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    bootstrap = installed(native_programs, tmp_path)
    (tmp_path / recovery.PAYLOAD).unlink()
    (tmp_path / recovery.HERE).mkdir()
    (tmp_path / recovery.HERE / "armed").write_bytes(b"armed")
    result = subprocess.run([str(bootstrap)], cwd=tmp_path, timeout=15)
    assert result.returncode != 0
    assert "Could not start UncleFarmer.exe." in said(message_file)


def test_a_rescue_runtime_that_refuses_after_an_update_keeps_the_app_closed(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    runtime = tmp_path / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
    (runtime.parent / recovery.JOURNAL).write_text("pending")
    result = subprocess.run([str(bootstrap), "--update", str(copier), "4242", "0.5.0", "ab" * 16],
                            cwd=tmp_path, env=dict(os.environ, UF_TEST_RECOVERY_EXIT="42"), timeout=15)
    assert result.returncode == 42
    assert started(tmp_path / "payload-started", 0.5) is None
    assert "Code: 42" in said(message_file)
    assert not (runtime.parent / NOT_STARTED).exists()


def staged_copier(native_programs: tuple[Path, Path], app: Path) -> Path:
    import shutil
    staged = app / "update" / "new" / "Uncle Farmer"
    staged.mkdir(parents=True)
    shutil.copy2(native_programs[1], staged / recovery.PAYLOAD)
    return staged / recovery.PAYLOAD


@pytest.mark.parametrize("copier_exit", [0, updater.RESTART_WITHHELD])
def test_the_bootstrap_runs_the_update_then_starts_the_updated_app(
        native_programs: tuple[Path, Path], tmp_path: Path, copier_exit: int) -> None:
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    token = "0123456789abcdef" * 2
    env = dict(os.environ, UF_TEST_COPIER_EXIT=str(copier_exit))
    result = subprocess.run([str(bootstrap), "--update", str(copier), "4242", "0.5.0-dev.7", token],
                            cwd=tmp_path, env=env, timeout=15)
    assert result.returncode == copier_exit
    args = (copier.parent / "copier-args.txt").read_bytes().decode("utf-16-le")
    assert args == '--apply-update "%s" 4242 0.5.0-dev.7 %s --bootstrap' % (tmp_path, token)
    assert not list(tmp_path.rglob("bootstrap-error-*.txt"))
    if copier_exit:
        assert started(tmp_path / "payload-started", 1) is None     # the copier withheld the restart
    else:
        assert started(tmp_path / "payload-started") == ""           # the updated app, started from its folder


@contextmanager
def old_app(running: bool) -> Generator[int]:
    """The process id of the app that asked for the update, still open or already closed. Its handle is
    held all along, so Windows cannot give the id to another process."""
    code = "import time; time.sleep(60)" if running else "pass"
    with subprocess.Popen([PYTHON, "-c", code]) as process:
        try:
            if not running:
                process.wait(timeout=30)
            yield process.pid
        finally:
            process.kill()


def interrupted_update(native_programs: tuple[Path, Path], app: Path) -> tuple[Path, Path]:
    """An installation whose copier will leave a journal pending: (bootstrap, copier)."""
    import shutil
    bootstrap = installed(native_programs, app)
    copier = staged_copier(native_programs, app)
    runtime = app / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
    (runtime.parent / recovery.JOURNAL).write_text("pending")
    return bootstrap, copier


def copier_note(code: int) -> str:
    return "The update copier stopped unexpectedly (code %d); the update may not have been applied." % code


@pytest.mark.parametrize("code", [1, 0xC0000005])
def test_a_crashed_copier_is_followed_by_a_recovery_and_a_restart(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, code: int) -> None:
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    env = dict(os.environ, UF_TEST_COPIER_EXIT=str(code), UF_TEST_REQUIRE_RECOVERY="1")
    with old_app(running=False) as pid:
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, env=env, timeout=30)
    assert result.returncode == 0
    assert (tmp_path / "recovery-started").exists()
    assert started(tmp_path / "payload-started") == "--recovered "
    (note,) = updater.take_bootstrap_errors(str(tmp_path))
    assert note == copier_note(code)
    assert updater.take_bootstrap_errors(str(tmp_path)) == []
    assert not message_file.exists()           # the started app says it


def test_a_crashed_copier_whose_recovery_fails_keeps_the_app_closed(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    env = dict(os.environ, UF_TEST_COPIER_EXIT="1", UF_TEST_RECOVERY_EXIT="42")
    with old_app(running=False) as pid:
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, env=env, timeout=30)
    assert result.returncode == 42
    assert started(tmp_path / "payload-started", 0.5) is None
    assert "Code: 42" in said(message_file)
    notes = updater.take_bootstrap_errors(str(tmp_path))
    assert len(notes) == 2 and copier_note(1) in notes


@pytest.mark.parametrize("copier_state", ["exits 1", "cannot start"])
def test_a_failed_copier_beside_the_open_app_starts_no_second_one(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, copier_state: str) -> None:
    """The new release fails before the app has closed: the app is there to say so."""
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    hold: AbstractContextManager[None] = locked(copier) if copier_state == "cannot start" else nullcontext()
    with old_app(running=True) as pid, hold:
        began = time.monotonic()
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_EXIT="1"), timeout=40)
        # ends by itself, while the app still waits for the copier's readiness
        assert time.monotonic() - began < updater.READY_SECONDS
    assert result.returncode != 0
    assert not (tmp_path / "recovery-started").exists()
    assert started(tmp_path / "payload-started", 0.5) is None
    # no box beside the open app, but the next start tells it: that app may be closing too slowly
    (note,) = updater.take_bootstrap_errors(str(tmp_path))
    assert note.startswith("The update copier stopped unexpectedly (code ")
    assert not message_file.exists()


def process_exists(pid: int) -> bool:
    """Windows still has this process: running, or ended with a handle to it held somewhere. Waits for
    its end."""
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x100000, False, pid)        # SYNCHRONIZE
    if not handle:
        return False
    kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 10000)
    kernel32.CloseHandle(ctypes.c_void_p(handle))
    return True


def test_the_bootstrap_holds_the_old_app_from_before_the_copier_runs(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """The old app may end long before the copier does, and Windows would give its number to another
    process: the bootstrap must not look it up only then."""
    import signal
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    # started by a program that ends at once, so that this test holds no handle to it
    start = ("import subprocess, sys; print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
             " stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid)")
    pid = int(subprocess.check_output([PYTHON, "-c", start], timeout=30))
    process = subprocess.Popen([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                               cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_WAIT="1", UF_TEST_COPIER_EXIT="1"))
    with process:
        try:
            assert started(copier.parent / "copier-args.txt") is not None
            os.kill(pid, signal.SIGTERM)
            time.sleep(2)       # Windows forgets an ended process nobody holds within a second
            assert process_exists(pid)
            (copier.parent / "copier-go").write_bytes(b"")
            assert process.wait(timeout=30) == 0
            assert started(tmp_path / "payload-started") == "--recovered "
        finally:
            (copier.parent / "copier-go").write_bytes(b"")
            process.kill()


def test_a_copier_that_cannot_start_after_the_app_closed_restarts_it(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    with old_app(running=False) as pid, locked(copier):
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, timeout=30)
    assert result.returncode == 0
    assert started(tmp_path / "payload-started") == "--recovered "
    (note,) = updater.take_bootstrap_errors(str(tmp_path))
    assert note.startswith("The update copier stopped unexpectedly (code ")


def test_the_bootstrap_restarts_an_app_that_closes_after_its_copier_crashed(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    with subprocess.Popen([PYTHON, "-c", "import time; time.sleep(3)"]) as closing:
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(closing.pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_EXIT="1"), timeout=30)
        assert closing.poll() is not None
    assert result.returncode == 0
    assert started(tmp_path / "payload-started") == "--recovered "


def beeps(app: Path) -> int:
    """How often bootstrap.exe would have beeped (BEEP_FILE is in the test's folder)."""
    note = app / "bootstrap-beeps.txt"
    return len(note.read_text().splitlines()) if note.exists() else 0


def update_taking(native_programs: tuple[Path, Path], app: Path, **more: str) -> int:
    """An update through the bootstrap whose copier and rescue runtime behave as more says."""
    bootstrap, copier = interrupted_update(native_programs, app)
    result = subprocess.run([str(bootstrap), "--update", str(copier), "4242", "0.5.0", "ab" * 16],
                            cwd=app, env=dict(os.environ, **more), timeout=60)
    assert started(app / "payload-started") is not None
    return result.returncode


def test_a_short_update_makes_no_sound(native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    assert update_taking(native_programs, tmp_path, UF_TEST_COPIER_MS="500") == 0
    assert beeps(tmp_path) == 0


def test_a_long_copy_beeps_after_ten_seconds(native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """The shipped times: a first beep at 10 s, the next at 15 s."""
    began = time.monotonic()
    assert update_taking(native_programs, tmp_path, UF_TEST_COPIER_MS="12000") == 0
    # one more for each further 5 s, on a machine slow enough to take that long
    assert 1 <= beeps(tmp_path) <= 1 + max(0, int((time.monotonic() - began - 10) / 5))


@pytest.mark.parametrize("worker", ["UF_TEST_COPIER_MS", "UF_TEST_RECOVERY_MS"])
def test_a_long_wait_beeps_again_and_again(
        native_programs: tuple[Path, Path], tmp_path: Path, worker: str) -> None:
    began = time.monotonic()
    assert update_taking(native_programs, tmp_path, **{worker: "3000", BEEP_MS: "500,500"}) == 0
    # no upper number of its own: a slow start of either program is waiting too
    assert 3 <= beeps(tmp_path) <= int((time.monotonic() - began) / 0.5) + 1


def test_the_waits_for_the_copier_and_the_rescue_runtime_add_up(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    # neither wait reaches the first beep alone
    assert update_taking(native_programs, tmp_path, UF_TEST_COPIER_MS="2000", UF_TEST_RECOVERY_MS="2000",
                         **{BEEP_MS: "3000,60000"}) == 0
    assert beeps(tmp_path) == 1


def test_no_beep_over_a_window_of_the_program_waited_for(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """The copier's box after a failed rollback is being read out. No journal: only the copier is
    waited for, and it has eight seconds to show its window before the first beep is due (a new
    program can take several seconds to start where it is scanned first). No second beep falls due:
    one could land while the ending program's window is already gone."""
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    result = subprocess.run([str(bootstrap), "--update", str(copier), "4242", "0.5.0", "ab" * 16], cwd=tmp_path,
                            env=dict(os.environ, UF_TEST_COPIER_MS="11000", UF_TEST_COPIER_WINDOW="1",
                                     **{BEEP_MS: "8000,60000"}), timeout=60)
    assert result.returncode == 0 and started(tmp_path / "payload-started") == ""
    assert beeps(tmp_path) == 0


@pytest.mark.parametrize("change", ["outside update/new", "not the app", "parent folder", "forward slash",
                                    "bad token", "bad pid"])
def test_the_bootstrap_refuses_an_update_request_it_cannot_trust(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, change: str) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    pid, token = "4242", "0123456789abcdef" * 2
    target: Path | str = copier
    if change == "outside update/new":
        other = tmp_path / "elsewhere"
        other.mkdir()
        target = Path(shutil.copy2(copier, other / recovery.PAYLOAD))
    elif change == "not the app":
        target = Path(shutil.copy2(copier, copier.parent / "other.exe"))
    elif change == "parent folder":
        target = "\\".join([str(tmp_path / "update" / "new"), "..", "..", recovery.PAYLOAD])
    elif change == "forward slash":
        shutil.copy2(copier, tmp_path / recovery.PAYLOAD)
        target = str(tmp_path / "update" / "new") + "/../../" + recovery.PAYLOAD
    elif change == "bad token":
        token = "not-a-token"
    else:
        pid = "12x"
    result = subprocess.run([str(bootstrap), "--update", str(target), pid, "0.5.0", token], cwd=tmp_path, timeout=15)
    assert result.returncode != 0
    assert not list(tmp_path.rglob("copier-args.txt"))
    assert started(tmp_path / "payload-started", 0.5) is None
    (note,) = updater.take_bootstrap_errors(str(tmp_path))
    assert note == "Invalid update request (Windows/process code 87). The update was not applied."
    assert "The update was not applied." in said(message_file)
    assert "La mise à jour n'a pas été appliquée." in said(message_file)


@pytest.mark.parametrize("request_args,sentence", [
    (["--update"], "The update was not applied."),
    (["--update", "<copier>", "4242", "0.5.0"], "The update was not applied."),
    (["--update", "<copier>", "4242", "0.5.0", "ab" * 16, "more"], "The update was not applied."),
    (["--relaunch"], "Uncle Farmer was not started."),
    (["--relaunch", "4242", "more"], "Uncle Farmer was not started."),
])
def test_a_mode_with_the_wrong_number_of_arguments_starts_nothing(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, request_args: list[str],
        sentence: str) -> None:
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    args = [str(copier) if arg == "<copier>" else arg for arg in request_args]
    result = subprocess.run([str(bootstrap)] + args, cwd=tmp_path, timeout=15)
    assert result.returncode == 87          # ERROR_INVALID_PARAMETER
    assert not list(tmp_path.rglob("copier-args.txt"))
    assert started(tmp_path / "payload-started", 0.5) is None
    (note,) = updater.take_bootstrap_errors(str(tmp_path))
    assert note.endswith("(Windows/process code 87). " + sentence)
    assert sentence in said(message_file)


def unwaitable_process() -> int:
    """The System process: Windows refuses to let an ordinary program wait for it."""
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x100000, False, 4)           # SYNCHRONIZE
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        pytest.skip("this account may wait for the System process")
    if ctypes.get_last_error() != 5:                            # ERROR_ACCESS_DENIED
        pytest.skip("no process here refuses to be waited for")
    return 4


def test_a_relaunch_goes_on_when_the_process_cannot_be_waited_for(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    bootstrap = installed(native_programs, tmp_path)
    result = subprocess.run([str(bootstrap), "--relaunch", str(unwaitable_process())], cwd=tmp_path, timeout=15)
    assert result.returncode == 0
    assert started(tmp_path / "payload-started") == ""
    assert not message_file.exists()


def test_a_failed_copier_starts_nothing_while_the_old_app_cannot_be_waited_for(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """Going on is for --relaunch only: an app that may still be open gets no second copy beside it."""
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    result = subprocess.run([str(bootstrap), "--update", str(copier), str(unwaitable_process()), "0.5.0", "ab" * 16],
                            cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_EXIT="1"), timeout=30)
    assert result.returncode == 1
    assert not (tmp_path / "recovery-started").exists()
    assert started(tmp_path / "payload-started", 0.5) is None


@pytest.mark.parametrize("mode", ["start", "relaunch", "update"])
def test_the_bootstrap_works_in_a_folder_outside_ascii(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, mode: str) -> None:
    app = tmp_path / "Uncle Farmer é日本"
    app.mkdir()
    bootstrap = installed(native_programs, app)
    copier = staged_copier(native_programs, app)
    command = [str(bootstrap)]
    if mode == "relaunch":
        command += ["--relaunch", "4242"]
    elif mode == "update":
        command += ["--update", str(copier), "4242", "0.5.0", "ab" * 16]
    result = subprocess.run(command, cwd=tmp_path, timeout=30)
    assert result.returncode == 0
    assert started(app / "payload-started") == ""
    if mode == "update":
        args = (copier.parent / "copier-args.txt").read_bytes().decode("utf-16-le")
        assert args.startswith('--apply-update "%s" 4242 ' % app)
    assert not message_file.exists()


def test_two_relaunches_at_once_start_the_app(native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    import shutil
    bootstrap = installed(native_programs, tmp_path)
    runtime = tmp_path / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    shutil.copy2(native_programs[1], runtime / recovery.PAYLOAD)
    (runtime.parent / "armed").write_bytes(b"armed")
    with old_app(running=False) as pid:
        command = [str(bootstrap), "--relaunch", str(pid)]
        with subprocess.Popen(command, cwd=tmp_path) as first, subprocess.Popen(command, cwd=tmp_path) as second:
            codes = [first.wait(timeout=30), second.wait(timeout=30)]
    # the second may be refused (the rescue copy locks the installation), never both
    assert 0 in codes
    assert started(tmp_path / "payload-started") is not None


@pytest.mark.parametrize("armed", [False, True])
def test_the_bootstrap_works_in_a_folder_with_a_very_long_path(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path, armed: bool) -> None:
    """About as long as Windows allows for the programs in it: what is deeper, the rescue copy, is
    past the old 260-character limit."""
    length = 235
    if len(str(tmp_path)) > length - 2:
        pytest.skip("the temporary folder's own path is already that long")
    app = tmp_path / ("d" * (length - len(str(tmp_path)) - 1))
    app.mkdir()
    bootstrap = installed(native_programs, app)
    if armed:
        (app / recovery.HERE).mkdir()
        (app / recovery.HERE / "armed").write_bytes(b"armed")
    result = subprocess.run([str(bootstrap)], cwd=app, timeout=15)
    assert result.returncode == 0
    assert started(app / "payload-started") == ("--recovered " if armed else "")
    assert not message_file.exists()


def test_a_copier_that_withholds_the_restart_is_followed_by_nothing(
        native_programs: tuple[Path, Path], tmp_path: Path, message_file: Path) -> None:
    """Even with a journal pending and the app closed: no recovery, no start, no note."""
    bootstrap, copier = interrupted_update(native_programs, tmp_path)
    with old_app(running=False) as pid:
        result = subprocess.run([str(bootstrap), "--update", str(copier), str(pid), "0.5.0", "ab" * 16],
                                cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_EXIT=str(updater.RESTART_WITHHELD)),
                                timeout=30)
    assert result.returncode == updater.RESTART_WITHHELD
    assert not (tmp_path / "recovery-started").exists()
    assert started(tmp_path / "payload-started", 0.5) is None
    assert updater.take_bootstrap_errors(str(tmp_path)) == [] and not message_file.exists()


def test_the_bootstrap_relaunches_only_after_the_process_has_ended(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    bootstrap = installed(native_programs, tmp_path)
    with subprocess.Popen([PYTHON, "-c", "import time; time.sleep(2)"]) as waiting:
        began = time.monotonic()
        result = subprocess.run([str(bootstrap), "--relaunch", str(waiting.pid)], cwd=tmp_path, timeout=30)
        assert waiting.poll() is not None              # the bootstrap returned only after it ended
    assert result.returncode == 0 and time.monotonic() - began >= 1.5
    assert started(tmp_path / "payload-started") == ""


def test_killing_the_bootstrap_takes_the_paused_copier_with_it(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """The app cancels a paused update by ending the process it started: bootstrap.exe."""
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    process = subprocess.Popen([str(bootstrap), "--update", str(copier), "4242", "0.5.0", "ab" * 16],
                               cwd=tmp_path, env=dict(os.environ, UF_TEST_COPIER_SLEEP="1"))
    note = copier.parent / "copier-pid.txt"
    deadline = time.monotonic() + 15
    while not note.exists() and time.monotonic() < deadline:
        time.sleep(.05)
    time.sleep(.2)
    copier_pid = int(note.read_bytes().decode("utf-16-le"))
    assert updater._alive(copier_pid)  # pyright: ignore[reportPrivateUsage]
    process.terminate()
    process.wait(timeout=10)
    deadline = time.monotonic() + 10
    while updater._alive(copier_pid) and time.monotonic() < deadline:  # pyright: ignore[reportPrivateUsage]
        time.sleep(.05)
    assert not updater._alive(copier_pid)  # pyright: ignore[reportPrivateUsage]
    assert started(tmp_path / "payload-started", 0.5) is None


def waiting_bootstrap(native_programs: tuple[Path, Path], app: Path,
                      program: bytes | None = None) -> tuple["subprocess.Popen[bytes]", Path]:
    """bootstrap.exe (or program, under its name) really running: it waits for its copier, which
    waits for a copier-go file."""
    bootstrap = installed(native_programs, app)
    if program is not None:
        bootstrap.write_bytes(program)
    copier = staged_copier(native_programs, app)
    process = subprocess.Popen([str(bootstrap), "--update", str(copier), "4242", "0.5.0", "ab" * 16],
                               cwd=app, env=dict(os.environ, UF_TEST_COPIER_WAIT="1"))
    assert started(copier.parent / "copier-args.txt") is not None
    return process, copier.parent / "copier-go"


def test_windows_renames_a_running_bootstrap_but_does_not_overwrite_it(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """What the exchange of bootstrap.exe stands on (updater._install_bootstrap): bootstrap.exe runs the
    very copier that replaces it."""
    process, go = waiting_bootstrap(native_programs, tmp_path)
    with process:
        try:
            bootstrap = tmp_path / updater.BOOTSTRAP
            (tmp_path / "new.exe").write_bytes(b"new bootstrap")
            with pytest.raises(PermissionError):
                os.replace(tmp_path / "new.exe", bootstrap)
            os.replace(bootstrap, tmp_path / "old.tmp")
            os.replace(tmp_path / "new.exe", bootstrap)
            assert bootstrap.read_bytes() == b"new bootstrap" and process.poll() is None
            with pytest.raises(PermissionError):
                os.remove(tmp_path / "old.tmp")        # still running: it goes with a later sweep
            go.write_bytes(b"")
            # the renamed bootstrap goes on: its copier ends, it starts the updated app
            assert process.wait(timeout=15) == 0
            assert started(tmp_path / "payload-started") == ""
            os.remove(tmp_path / "old.tmp")
        finally:
            go.write_bytes(b"")
            process.kill()


def test_a_running_bootstrap_of_an_older_revision_is_replaced(
        native_programs: tuple[Path, Path], tmp_path: Path) -> None:
    """The real exchange: a real bootstrap.exe without a revision (as those published before it),
    running, is replaced by the built one; it goes on, and a later sweep removes its file."""
    built = native_programs[0].read_bytes()
    mark = updater.BOOTSTRAP_REVISION_MARKER
    older = built.replace(mark, b"X" * len(mark))
    process, go = waiting_bootstrap(native_programs, tmp_path, older)
    with process:
        try:
            bootstrap = tmp_path / updater.BOOTSTRAP
            assert updater.bootstrap_revision(str(bootstrap)) == 2
            (tmp_path / recovery.HERE).mkdir(exist_ok=True)
            lines: list[str] = []
            updater._install_bootstrap(str(tmp_path), str(native_programs[0].parent),  # pyright: ignore[reportPrivateUsage]
                                       lines.append)
            assert lines == ["installed bootstrap.exe"]
            assert bootstrap.read_bytes() == built and process.poll() is None
            (old,) = (tmp_path / recovery.HERE).glob("bootstrap-old-*.tmp")
            assert old.read_bytes() == older
            go.write_bytes(b"")
            assert process.wait(timeout=15) == 0
            assert started(tmp_path / "payload-started") == ""
            updater._sweep_bootstrap_leftovers(str(tmp_path))  # pyright: ignore[reportPrivateUsage]
            assert not list((tmp_path / recovery.HERE).glob("bootstrap-*.tmp"))
        finally:
            go.write_bytes(b"")
            process.kill()


def test_the_app_hands_an_unfinished_update_to_the_bootstrap(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import __main__ as entry
    app, _ = trees
    (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    (app / recovery.HERE / "runtime").mkdir(parents=True)
    (app / recovery.HERE / "runtime" / recovery.PAYLOAD).write_bytes(b"rescue copy")     # what bootstrap.exe runs
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")        # an interrupted, unfinished update
    launched: list[list[str]] = []
    def popen(args: list[str], **kwargs: object) -> None:
        launched.append(args)
    monkeypatch.setattr(subprocess, "Popen", popen)
    from unclefarmer import paths
    monkeypatch.setattr(paths, "APP", str(app))
    monkeypatch.setattr(paths, "frozen", lambda: True)
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe"])
    with pytest.raises(SystemExit) as stopped:
        entry.main()
    assert stopped.value.code == 0
    assert launched == [[str(app / recovery.BOOTSTRAP), "--relaunch", str(os.getpid())]]


def test_the_app_never_hands_the_update_back_right_after_a_recovery(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    import ctypes
    from unclefarmer import __main__ as entry, paths
    app, _ = trees
    (app / recovery.BOOTSTRAP).write_bytes(b"bootstrap " + updater.BOOTSTRAP_MARKER)
    (app / recovery.HERE / "runtime").mkdir(parents=True)
    (app / recovery.HERE / "runtime" / recovery.PAYLOAD).write_bytes(b"rescue copy")
    recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")    # its owner, this process, still runs
    monkeypatch.setattr(recovery, "OWNER_WAIT", 0.2)
    launched: list[list[str]] = []
    shown: list[str] = []
    def popen(args: list[str], **kwargs: object) -> None:
        launched.append(args)
    monkeypatch.setattr(subprocess, "Popen", popen)
    def box(owner: object, text: str, title: str, flags: int) -> None:
        shown.append(text)
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", box)
    monkeypatch.setattr(paths, "APP", str(app))
    monkeypatch.setattr(paths, "frozen", lambda: True)
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--recovered"])
    with pytest.raises(SystemExit) as stopped:
        entry.main()
    assert stopped.value.code != 0 and launched == []
    assert shown and "bootstrap.exe" in shown[0]


def test_a_finished_or_absent_update_needs_no_bootstrap(trees: tuple[Path, Path]) -> None:
    from unclefarmer import __main__ as entry
    app, _ = trees
    assert not entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    record = recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    assert entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    recovery.save(str(app), record, "ROLLED_BACK", "test")
    assert not entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]
    (app / recovery.HERE / recovery.JOURNAL).write_text("{torn")
    (app / recovery.HERE / (recovery.JOURNAL + ".prev")).write_text("{torn")
    assert entry._unfinished_update(str(app))  # pyright: ignore[reportPrivateUsage]


def test_an_app_started_after_a_recovery_opens_when_the_update_is_finished(
        trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """bootstrap.exe also passes --recovered when it could not start the rescue copy."""
    import ctypes
    from unclefarmer import __main__ as entry, paths
    app, _ = trees
    record = recovery.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    recovery.save(str(app), record, "ROLLED_BACK", "test")
    def box(owner: object, text: str, title: str, flags: int) -> None:
        pytest.fail("a finished update needs no message: %s" % text)
    monkeypatch.setattr(ctypes.windll.user32, "MessageBoxW", box)
    monkeypatch.setattr(updater, "update_holder", lambda: None)
    monkeypatch.setattr(paths, "APP", str(app))
    entry._check_updates_state(True)  # pyright: ignore[reportPrivateUsage]


def short_name(path: Path) -> str:
    import ctypes
    buffer = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 32768)
    return buffer.value if 0 < n < 32768 else str(path)


@pytest.mark.parametrize("short_side", ["bootstrap", "copier"])
def test_the_bootstrap_accepts_short_and_long_names_of_the_same_folder(
        native_programs: tuple[Path, Path], tmp_path: Path, short_side: str) -> None:
    """Found by the real-binary test: the app named its folder by the 8.3 name, Windows told the
    bootstrap the long one, and a valid update was refused."""
    bootstrap = installed(native_programs, tmp_path)
    copier = staged_copier(native_programs, tmp_path)
    short_bootstrap, short_copier = short_name(bootstrap), short_name(copier)
    if short_bootstrap == str(bootstrap):
        pytest.skip("this volume has no 8.3 names")
    command = [short_bootstrap if short_side == "bootstrap" else str(bootstrap), "--update",
               short_copier if short_side == "copier" else str(copier), "4242", "0.5.0", "ab" * 16]
    result = subprocess.run(command, cwd=tmp_path, timeout=15)
    assert result.returncode == 0
    assert started(tmp_path / "payload-started") == ""


def test_the_rescue_runtime_accepts_its_own_short_name(trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """Found by the real-binary test, and why an updated copy never opened again: a frozen app's
    sys.executable is the 8.3 short name when a folder has spaces ("Uncle Farmer"), bootstrap.exe
    passes the long one, and the rescue runtime refused to run, so nothing was started."""
    from unclefarmer import __main__ as entry
    app, _ = trees
    runtime = app / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    (runtime / recovery.PAYLOAD).write_bytes(b"rescue")
    short = short_name(runtime / recovery.PAYLOAD)
    if short == str(runtime / recovery.PAYLOAD):
        pytest.skip("this volume has no 8.3 names")
    calls: list[str] = []
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--recover-update", str(app)])
    monkeypatch.setattr(sys, "executable", short)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    def recovered(path: str) -> str:
        calls.append(path)
        return "COMMITTED"
    monkeypatch.setattr(recovery, "recover", recovered)
    entry.main()
    assert calls == [str(app)]


@pytest.mark.parametrize("written_short", [True, False])
def test_a_journal_reads_under_the_short_and_the_long_name(trees: tuple[Path, Path], written_short: bool) -> None:
    app, _ = trees
    short = short_name(app)
    if short == str(app):
        pytest.skip("this volume has no 8.3 names")
    writer, reader = (short, str(app)) if written_short else (str(app), short)
    record = recovery.begin(writer, "0.4.0", "0.5.0", "DOWNLOADING")
    loaded = recovery.load(reader)
    assert loaded is not None and loaded["id"] == record["id"]
    recovery.save(reader, loaded, "ROLLED_BACK", "test")
    assert recovery.recover(reader) == "ROLLED_BACK"


def test_the_rescue_runtime_accepts_nuitkas_python_exe(trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """Found by the real-binary test: in a Nuitka build sys.executable is a python.exe beside
    UncleFarmer.exe. The rescue entry compared it with the exe's own name and refused every
    recovery, so the old front door never started an updated copy."""
    from unclefarmer import __main__ as entry
    app, _ = trees
    runtime = app / recovery.HERE / "runtime"
    runtime.mkdir(parents=True)
    calls: list[str] = []
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--recover-update", str(app)])
    monkeypatch.setattr(sys, "executable", os.path.join(short_name(runtime), "python.exe"))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    def recovered(path: str) -> str:
        calls.append(path)
        return "COMMITTED"
    monkeypatch.setattr(recovery, "recover", recovered)
    entry.main()
    assert calls == [str(app)]


def test_python_exe_elsewhere_is_still_refused(trees: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import __main__ as entry
    app, _ = trees
    monkeypatch.setattr(sys, "argv", ["UncleFarmer.exe", "--recover-update", str(app)])
    monkeypatch.setattr(sys, "executable", str(app / "python.exe"))       # the installation, not the rescue copy
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    def refused(path: str) -> str:
        pytest.fail("recovery ran outside the rescue runtime")
    monkeypatch.setattr(recovery, "recover", refused)
    with pytest.raises(SystemExit) as stopped:
        entry.main()
    assert stopped.value.code == 1
