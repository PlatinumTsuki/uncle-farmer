"""sign_release.py and verify_release.py: what one signs, the app and the other accept. Every key
here is made by the test, or is a TEST ONLY one."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization

import sign_release
import update_test_key as test_key
import verify_release
from conftest import returning
from unclefarmer import update_keys, update_trust

PASSWORD = "test only, never a real one"


@pytest.fixture(autouse=True)
def typed(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The password typed at every prompt; change [0] to type another."""
    answer = [PASSWORD]
    monkeypatch.setattr(sign_release.getpass, "getpass", lambda prompt="": answer[0])
    monkeypatch.delenv(update_trust.TEST_KEYS_VARIABLE, raising=False)
    return answer


def release_zip(folder: Path, version: str = "2.0.0", channel: str = "master") -> str:
    path = folder / ("UncleFarmer-%s.zip" % version)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Uncle Farmer/UncleFarmer.exe", "exe " + version)
        z.writestr("Uncle Farmer/build.json", json.dumps({"version": version, "channel": channel}))
        z.writestr("Uncle Farmer/data/x.json", "{}")
    return str(path)


def key_file(folder: Path, key_id: str = test_key.PRIMARY, password: str = PASSWORD) -> str:
    """A TEST ONLY key as a key file, as new-key makes them."""
    path = folder / (key_id + ".pem")
    encryption = (serialization.BestAvailableEncryption(password.encode()) if password
                  else serialization.NoEncryption())
    path.write_bytes(test_key.private(key_id).private_bytes(serialization.Encoding.PEM,
                                                            serialization.PrivateFormat.PKCS8, encryption))
    return "%s=%s" % (key_id, path)


def public_keys(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = folder / "keys.json"
    path.write_text(json.dumps(test_key.KEYS), encoding="utf-8")
    monkeypatch.setenv(update_trust.TEST_KEYS_VARIABLE, str(path))


@pytest.mark.parametrize("version, channel, days", [("2.0.0", "master", 400), ("2.0.1-dev.7", "dev", 45)])
def test_what_is_signed_is_what_the_app_accepts(tmp_path: Path, version: str, channel: str, days: int) -> None:
    zip_path = release_zip(tmp_path, version, channel)
    manifest_path, signature_path = sign_release.sign(zip_path, channel, 3, [key_file(tmp_path)])
    assert Path(manifest_path).name == update_trust.manifest_name(version)
    data = Path(manifest_path).read_bytes()
    signed = verify_release.check(zip_path, data, Path(signature_path).read_bytes(), test_key.KEYS)
    assert (signed.version, signed.channel, signed.sequence) == (version, channel, 3)
    assert signed.files is not None and sorted(signed.files) == [
        "Uncle Farmer/UncleFarmer.exe", "Uncle Farmer/build.json", "Uncle Farmer/data/x.json"]
    lasts = update_trust._moment(signed.expires_at) - update_trust._moment(signed.issued_at)  # pyright: ignore[reportPrivateUsage]
    assert lasts == days * 86400


def test_two_keys_and_an_output_folder(tmp_path: Path) -> None:
    zip_path, out = release_zip(tmp_path), tmp_path / "out"
    out.mkdir()
    keys = [key_file(tmp_path), key_file(tmp_path, test_key.BACKUP)]
    paths = sign_release.sign(zip_path, "master", 1, keys, str(out), 10, "1.0.0", [test_key.OTHER])
    assert [Path(p).parent for p in paths] == [out, out]
    written = json.loads(Path(paths[1]).read_bytes())
    assert [s["key_id"] for s in written["signatures"]] == [test_key.PRIMARY, test_key.BACKUP]
    manifest = json.loads(Path(paths[0]).read_bytes())
    assert manifest["min_version"] == "1.0.0" and manifest["revoked_keys"] == [test_key.OTHER]


def nothing_written(folder: Path) -> bool:
    return not list(folder.glob("*.manifest.*"))


@pytest.mark.parametrize("channel, sequence, days, min_version, message", [
    ("dev", 1, None, "", "master channel"),
    ("master", -1, None, "", "can't be read"),
    ("master", 1, 0, "", "--days"),
    ("master", 1, None, "3.0.0", "older"),
])
def test_what_the_app_would_refuse_is_not_written(tmp_path: Path, channel: str, sequence: int, days: int | None,
                                                  min_version: str, message: str) -> None:
    with pytest.raises(verify_release.Problem, match=message):
        sign_release.sign(release_zip(tmp_path), channel, sequence, [key_file(tmp_path)], days=days,
                          min_version=min_version)
    assert nothing_written(tmp_path)


def test_a_build_json_of_the_wrong_channel(tmp_path: Path) -> None:
    with pytest.raises(verify_release.Problem, match="channel"):
        verify_release.build_info(release_zip(tmp_path, "2.0.0-dev.1", "master"))
    (tmp_path / "not.zip").write_bytes(b"no")
    with pytest.raises(verify_release.Problem, match="not a release zip"):
        verify_release.build_info(str(tmp_path / "not.zip"))


def test_a_key_without_a_password_and_a_wrong_password(tmp_path: Path, typed: list[str]) -> None:
    zip_path = release_zip(tmp_path)
    with pytest.raises(verify_release.Problem, match="not protected"):
        sign_release.sign(zip_path, "master", 1, [key_file(tmp_path, password="")])
    spec = key_file(tmp_path)
    typed[0] = "another"
    with pytest.raises(verify_release.Problem, match="wrong password"):
        sign_release.sign(zip_path, "master", 1, [spec])
    with pytest.raises(verify_release.Problem, match="--key is"):
        sign_release.sign(zip_path, "master", 1, ["no-file"])
    assert nothing_written(tmp_path)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows permissions")
def test_a_key_everyone_can_read_is_refused(tmp_path: Path) -> None:
    spec = key_file(tmp_path)
    path = spec.partition("=")[2]
    subprocess.run(["icacls", path, "/grant", "*S-1-1-0:R"], check=True, capture_output=True)
    zip_path = release_zip(tmp_path)
    with pytest.raises(verify_release.Problem, match="can be read by Everyone") as refused:
        sign_release.sign(zip_path, "master", 1, [spec])
    command = str(refused.value).splitlines()[-1].strip()
    assert "%" not in command          # cmd's variables mean nothing to PowerShell
    subprocess.run(command, check=True, capture_output=True)      # the command it gives does restrict it
    assert not sign_release.readable_by_others(path)
    sign_release.sign(zip_path, "master", 1, [spec])      # and signing goes through


def test_a_key_made_inside_the_repository_is_warned_about_last(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sign_release, "ROOT", str(tmp_path))
    sign_release.new_key("TEST-ONLY-NEW", "primary", str(tmp_path / "new.pem"))
    assert capsys.readouterr().out.rstrip().splitlines()[-1].startswith("WARNING: the private key is inside")


@pytest.mark.parametrize("sddl, expected", [
    ("D:AI(A;ID;FA;;;SY)(A;ID;FA;;;BA)(A;ID;FA;;;S-1-5-21-1-2-3-1001)", []),
    ("D:(A;;FR;;;WD)", ["Everyone"]),
    ("D:(A;ID;0x1200a9;;;BU)(A;;0x1301bf;;;AU)", ["Users", "Authenticated Users"]),
    ("D:(D;;FA;;;WD)(A;;0x100116;;;BU)", []),      # a denial, and write only
])
def test_who_an_access_list_lets_read(sddl: str, expected: list[str]) -> None:
    assert sign_release.readable_in(sddl) == expected


def test_new_key(tmp_path: Path, typed: list[str], capsys: pytest.CaptureFixture[str],
                 monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "new.pem"
    args = ["new-key", "--key-id", "TEST-ONLY-NEW", "--role", "backup", "--out", str(path)]
    assert sign_release.main(args) == 0
    out = capsys.readouterr().out
    assert PASSWORD not in out and "PRIVATE KEY" not in out
    entry = json.loads(out[out.index("{"):])
    assert (entry["key_id"], entry["role"]) == ("TEST-ONLY-NEW", "backup")
    assert not sign_release.readable_by_others(str(path))
    before = path.read_bytes()
    assert sign_release.main(args) == 1          # never over an existing key
    assert path.read_bytes() == before
    zip_path = release_zip(tmp_path, "2.0.1-dev.7", "dev")
    signing = ["sign", zip_path, "--channel", "dev", "--key", "TEST-ONLY-NEW=%s" % path]
    assert sign_release.main(signing) == 1       # the run that built it must be named (test_dev_publishing)
    monkeypatch.setattr(sign_release, "_sequence", returning(7))
    assert sign_release.main(signing) == 0
    typed[0] = ""
    assert sign_release.main(["new-key", "--key-id", "x", "--role", "primary",
                              "--out", str(tmp_path / "none.pem")]) == 1
    assert not (tmp_path / "none.pem").exists()


@pytest.mark.parametrize("password, said", [
    ("\x16", "right click"),                          # Ctrl+V at the prompt of a classic console
    ("long enough, but\x16 with it", "right click"),
    ("a tab\tin the middle", "right click"),
    ("eleven char", "12 characters or more"),
    ("", "without a password"),
])
def test_a_password_that_protects_nothing_makes_no_key(tmp_path: Path, typed: list[str],
                                                       capsys: pytest.CaptureFixture[str], password: str,
                                                       said: str) -> None:
    typed[0] = password
    path = tmp_path / "new.pem"
    assert sign_release.main(["new-key", "--key-id", "x", "--role", "primary", "--out", str(path)]) == 1
    out = capsys.readouterr().out
    assert said in out and not path.exists()
    assert not password or password not in out


def test_twelve_characters_are_enough(tmp_path: Path, typed: list[str]) -> None:
    typed[0] = "twelve chars"
    path = tmp_path / "new.pem"
    assert sign_release.main(["new-key", "--key-id", "x", "--role", "primary", "--out", str(path)]) == 0
    assert path.exists()


def test_the_command_to_verify(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                               capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(update_trust, "KEYS", [])
    zip_path = release_zip(tmp_path)
    assert verify_release.main([zip_path]) == 1
    assert "lists no signing key" in capsys.readouterr().out
    public_keys(tmp_path, monkeypatch)
    assert verify_release.main([zip_path]) == 1              # no manifest beside it yet
    assert "can't read" in capsys.readouterr().out
    manifest_path, _signature = sign_release.sign(zip_path, "master", 1, [key_file(tmp_path)])
    assert verify_release.main([zip_path]) == 0
    assert capsys.readouterr().out.startswith("OK: Uncle Farmer 2.0.0")
    with open(zip_path, "ab") as f:
        f.write(b"x")
    assert verify_release.main([zip_path, "--manifest", manifest_path]) == 1
    assert "NOT VERIFIED" in capsys.readouterr().out


def test_the_test_keys_are_not_in_the_app() -> None:
    public = {k["public_key"] for k in test_key.KEYS}
    assert not any(k["public_key"] in public or k["key_id"].startswith("TEST") for k in update_keys.KEYS)
    assert not os.environ.get(update_trust.TEST_KEYS_VARIABLE)
