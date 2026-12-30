"""The CI build: the Windows folder, zipped, checked, described and checksummed, ready to upload.

    python ci_build.py build --type development|production [--out DIR]
    python ci_build.py verify-agent <unclefarmer-agent.jar>
    python ci_build.py publish-dev --zip <built zip> --signature-dir DIR --run <run id> [--sha256 <zip's SHA-256>]
                                   [--version <x.y.z-dev.N>] [--sha <commit>] [--keep N]
    python ci_build.py draft-stable --zip <built zip> --signature-dir DIR --run <run id> [--sha256 <zip's SHA-256>]
                                    [--version <x.y.z>] [--sha <commit>]
    python ci_build.py is-published --version <version>
    python ci_build.py leftover-draft
    python ci_build.py fetch --id <artifact id> --out DIR

build is what the workflow's build job runs once every test job has passed. It changes nothing in
how a release is made: build_exe.py builds the folder (with its own folder check) and release.py's
make_zip zips it, as for a release. Then:

  1. the zip is opened and read back, and must hold everything build_exe.REQUIRED names;
  2. the built exe checks itself without a window (UncleFarmer.exe --self-test, selftest.py) within
     SMOKE_SECONDS, so a build that can't start or can't find its data never gets uploaded;
  3. build-info.json says what the build is (version, release version, channel, type, branch,
     commit, time, run, tools);
  4. <zip>.sha256 holds the zip's SHA-256 ("<hash> *<name>", as sha256sum writes it), computed on
     the finished zip and checked again by reading the file back.

Names: UncleFarmer-dev-<short sha>.zip for a development build, UncleFarmer-master-<version>-<short
sha>.zip for a production one. The version is the project's own (unclefarmer/__init__.py): this
script never changes it. GITHUB_* variables say the branch, commit and run; outside GitHub git does.

The release version is what the updater compares: the version itself for a production build,
<version>-dev.<run number> for a development one (0.9.0-dev.57: the 57th CI run, made after
0.9.0). Before zipping, build.json beside the exe says it and the channel (updater.write_build),
so the installed copy knows which build it is.

publish-dev publishes a development build (ci.yml's publish-dev job, after sign_release.py ci-sign) and
draft-stable makes the DRAFT of a stable release (ci.yml's draft-stable job, after ci-sign --channel
master), which a person publishes, never this script. Players' copies refuse a release that isn't well
signed, so both first take it as they will: with the keys of the build itself, then with those of
each version already published, as its own update_keys.py lists them (read, never run). When the
copies of the newest version of that channel would refuse it, or anything else is wrong, nothing is
published nor drafted. Neither signs anything or holds a key. A release signed by hand goes through
them too (docs/UPDATER_SIGNING.md).

The zip must be the one its run on that branch built: GitHub is asked about the run (--run, this very
run in CI), and the zip is compared with the SHA-256 the build job gave (--sha256) or, by hand, with
the run's artifacts fetched again. sign_release.py sign asks the same before it signs.

A run that was run again can hold several artifacts of one name, one for each time a job made it, and
their ids don't follow the order they were made in: asking for a name can give an old one. So the
workflow's jobs hand on the id of what they upload, and fetch unpacks the artifact of that id. By hand,
the zip may be that of any of the run's builds.

A version that is already published is left as it is, and both say so. The new one goes up as a draft,
which is read back and compared before anything else. publish-dev then publishes it as a GitHub
PRE-release tagged v<release version>, never marked latest, so the master channel (GitHub's latest
release) never sees it, and keeps only the newest --keep of them: older ones are deleted with their
tags. It never touches another kind of release (one must be a pre-release AND have a dev tag to be
deleted). draft-stable only ever replaces drafts of that same version, and never one of a later run or
one signed by hand.

While the build's update_keys.py lists no key for development builds, publish-dev publishes it without
a signature, and replaces the pre-release of the same run.

Both need gh (GH_TOKEN and GITHUB_REPOSITORY come from the workflow) and the packages of the signing
group. is-published says (published=yes or no) whether v<version> is published already: CI then signs
nothing. leftover-draft names the drafts of this version that are on GitHub when a run failed.

verify-agent checks a built jar: the manifest's Premain-Class, and that every class targets the
game's Java 8 (class file major version 52 or lower).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, cast

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from unclefarmer import update_keys  # noqa: E402  (standard library only, as leftover-draft needs)

TYPES = {"development": "dev", "production": "master"}      # the channel, which is the branch's name too
# the dev channel's version (updater.DEV_VERSION: a test keeps the two the same) and its tag
DEV_VERSION = re.compile(r"^\d+\.\d+\.\d+-dev\.\d+$")
DEV_TAG = re.compile(r"^v\d+\.\d+\.\d+-dev\.\d+$")
DEV_KEEP = 10               # dev pre-releases kept on GitHub (the updater looks through 30)
STABLE_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
STABLE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
SHAPES = {"dev": (DEV_VERSION, "a development build", "x.y.z-dev.N"),
          "master": (STABLE_VERSION, "a stable release", "x.y.z")}
# a signed release's two files (update_trust.py's names: a test keeps them the same)
MANIFEST_NAME = "UncleFarmer-%s.manifest.json"
SIGNATURE_NAME = "UncleFarmer-%s.manifest.sig"
SMOKE_SECONDS = 120
JAVA8 = 52                  # class file major version of Java 8, the game's own Java
PREMAIN = "unclefarmer.agent.BotAgent"


def fail(why: str) -> None:
    """Stop with the reason as a GitHub Actions error line (shown on the run's summary page)."""
    print("::error::%s" % why if os.environ.get("GITHUB_ACTIONS") else "error: %s" % why, flush=True)
    sys.exit(1)


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True, check=True).stdout.strip()


def commit() -> tuple[str, str]:
    """(full sha, branch): GitHub's own variables in a workflow, else the checkout's HEAD."""
    sha = os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD")
    branch = os.environ.get("GITHUB_REF_NAME") or git("rev-parse", "--abbrev-ref", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        fail("not a commit sha: %r" % sha)
    return sha, branch


def zip_name(build_type: str, version: str, sha: str) -> str:
    """UncleFarmer-dev-<short>.zip or UncleFarmer-master-<version>-<short>.zip."""
    short = sha[:7]
    if build_type == "development":
        return "UncleFarmer-dev-%s.zip" % short
    if build_type == "production":
        return "UncleFarmer-master-%s-%s.zip" % (version, short)
    fail("unknown build type %r (development or production)" % build_type)
    return ""


def run_number() -> int:
    """The workflow's run number (it only grows, on every branch); 0 outside GitHub."""
    try:
        return max(0, int(os.environ.get("GITHUB_RUN_NUMBER") or 0))
    except ValueError:
        return 0


def release_version(build_type: str, version: str, run: int) -> str:
    """What the updater compares: 0.9.0 for a production build, 0.9.0-dev.57 for a development one."""
    if build_type == "production":
        return version
    if build_type == "development":
        return "%s-dev.%d" % (version, run)
    fail("unknown build type %r (development or production)" % build_type)
    return ""


def tool_version(cmd: list[str]) -> str:
    """The first line a tool prints about its version, or "unknown"."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    lines = (r.stdout + r.stderr).strip().splitlines()
    return lines[0].strip() if lines else "unknown"


def java_version() -> str:
    home = os.environ.get("JAVA_HOME")
    javac = os.path.join(home, "bin", "javac") if home else "javac"
    return tool_version([javac, "-version"])


def build_info(build_type: str, version: str, sha: str, branch: str, zip_path: str, digest: str,
               release: str | None = None) -> dict[str, Any]:
    env = os.environ
    return {
        "application": "Uncle Farmer",
        "version": version,
        "release_version": release or version,
        "channel": TYPES.get(build_type, ""),
        "build_type": build_type,
        "branch": branch,
        "commit": sha,
        "commit_short": sha[:7],
        "built_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workflow_run_id": env.get("GITHUB_RUN_ID"),
        "workflow_run_number": env.get("GITHUB_RUN_NUMBER"),
        "workflow_run_attempt": env.get("GITHUB_RUN_ATTEMPT"),
        "repository": env.get("GITHUB_REPOSITORY"),
        "python": platform.python_version(),
        "java": java_version(),
        "upx": tool_version([os.path.join(env["UPX_DIR"], "upx"), "--version"]) if env.get("UPX_DIR")
        else tool_version(["upx", "--version"]),
        "os": "%s %s (%s)" % (platform.system(), platform.version(), platform.machine()),
        "runner": {"os": env.get("RUNNER_OS"), "arch": env.get("RUNNER_ARCH"), "name": env.get("RUNNER_NAME"),
                   "image": env.get("ImageOS"), "image_version": env.get("ImageVersion")},
        "package": os.path.basename(zip_path),
        "package_bytes": os.path.getsize(zip_path),
        "sha256": digest,
    }


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_checksum(zip_path: str) -> str:
    """<zip>.sha256 beside the zip, from the finished file, checked by reading it back."""
    digest = sha256_of(zip_path)
    sum_path = zip_path + ".sha256"
    with open(sum_path, "w", encoding="ascii", newline="\n") as f:
        f.write("%s *%s\n" % (digest, os.path.basename(zip_path)))
    with open(sum_path, encoding="ascii") as f:
        written = f.read().split()[0]
    if written != digest or sha256_of(zip_path) != digest:
        fail("the checksum file doesn't match %s" % zip_path)
    return digest


def verify_zip(zip_path: str, required: tuple[str, ...]) -> list[str]:
    """Open the zip, read every member back (CRC check), and find each required path under
    "Uncle Farmer/". Returns what is missing; a broken zip stops here."""
    import fnmatch
    try:
        with zipfile.ZipFile(zip_path) as z:
            bad = z.testzip()
            if bad:
                fail("%s: %s is damaged" % (zip_path, bad))
            names = z.namelist()
    except zipfile.BadZipFile as e:
        fail("%s is not a readable zip: %s" % (zip_path, e))
        return []
    if not names or any(not n.startswith("Uncle Farmer/") for n in names):
        fail("%s must hold one 'Uncle Farmer' folder" % zip_path)
    inside = [n[len("Uncle Farmer/"):] for n in names]
    missing: list[str] = []
    for pattern in required:
        if not any(fnmatch.fnmatch(n, pattern) or n.startswith(pattern.rstrip("/") + "/") for n in inside):
            missing.append(pattern)
    return missing


def smoke_test(zip_path: str, work: str) -> dict[str, Any]:
    """Unpack the zip into work and run its exe's --self-test, with a time limit."""
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(work)
    exe = os.path.join(work, "Uncle Farmer", "UncleFarmer.exe")
    report = os.path.join(work, "self-test.json")
    try:
        code = subprocess.run([exe, "--self-test", report], timeout=SMOKE_SECONDS).returncode
    except subprocess.TimeoutExpired:
        fail("the built exe's self-test didn't finish in %d s" % SMOKE_SECONDS)
        return {}
    except OSError as e:
        fail("the built exe didn't start: %s" % e)
        return {}
    if not os.path.isfile(report):
        fail("the built exe wrote no self-test report (exit code %d)" % code)
    with open(report, encoding="utf-8") as f:
        result: dict[str, Any] = json.load(f)
    for row in result.get("checks", []):
        print("   self-test %-16s %s  %s" % (row["check"], "ok" if row["ok"] else "FAILED", row["detail"]), flush=True)
    if code != 0 or not result.get("ok") or not result.get("frozen"):
        fail("the built exe's self-test failed (exit code %d): see the lines above" % code)
    return result


def build(build_type: str, out: str) -> None:
    import build_exe
    import release
    from unclefarmer import __version__
    sha, branch = commit()
    head = git("rev-parse", "HEAD")
    if head != sha:
        fail("the checkout is at %s, not the commit that was tested (%s)" % (head, sha))
    from unclefarmer import updater
    name = zip_name(build_type, __version__, sha)
    rv = release_version(build_type, __version__, run_number())
    print("== building %s (%s %s, %s at %s)" % (name, build_type, rv, branch, sha), flush=True)
    build_exe.main(full=True)
    updater.write_build(build_exe.OUT, rv, TYPES[build_type], sha)
    os.makedirs(out, exist_ok=True)
    zip_path = os.path.join(out, name)
    if os.path.exists(zip_path):
        os.remove(zip_path)
    release.make_zip(__version__, zip_path)
    print("== checking the zip", flush=True)
    missing = verify_zip(zip_path, build_exe.REQUIRED)
    if missing:
        fail("%s lacks: %s" % (name, ", ".join(missing)))
    print("== the built exe's self-test", flush=True)
    smoke_test(zip_path, os.path.join(out, "smoke"))
    shutil.rmtree(os.path.join(out, "smoke"), ignore_errors=True)
    print("== checksum and build info", flush=True)
    digest = write_checksum(zip_path)
    info = build_info(build_type, __version__, sha, branch, zip_path, digest, rv)
    with open(os.path.join(out, "build-info.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, indent=2)
    print("built %s (%.1f MB), sha256 %s" % (zip_path, info["package_bytes"] / 1e6, digest), flush=True)
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write("artifact=%s\nzip=%s\nrelease_version=%s\nsha256=%s\n" % (name[:-len(".zip")], zip_path, rv, digest))


def class_major(data: bytes) -> int:
    """A class file's major version (CAFEBABE, minor, major)."""
    if len(data) < 8 or data[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("not a class file")
    return struct.unpack(">H", data[6:8])[0]


def verify_agent(jar: str) -> None:
    """The jar the game loads: a manifest naming the agent's entry class, and Java 8 class files."""
    if not os.path.isfile(jar):
        fail("no agent jar at %s" % jar)
    try:
        with zipfile.ZipFile(jar) as z:
            manifest = z.read("META-INF/MANIFEST.MF").decode("utf-8")
            classes = [n for n in z.namelist() if n.endswith(".class")]
            too_new = sorted({n for n in classes if class_major(z.read(n)) > JAVA8})
    except (zipfile.BadZipFile, KeyError, ValueError) as e:
        fail("%s is not a usable agent jar: %s" % (jar, e))
        return
    if "Premain-Class: %s" % PREMAIN not in manifest:
        fail("%s: the manifest doesn't name Premain-Class %s" % (jar, PREMAIN))
    if not any(n == PREMAIN.replace(".", "/") + ".class" for n in classes):
        fail("%s doesn't hold %s" % (jar, PREMAIN))
    if too_new:
        fail("%s: classes newer than Java 8 (the game's Java can't load them): %s" % (jar, ", ".join(too_new[:5])))
    print("agent jar ok: %d classes, all Java 8 (major <= %d), Premain-Class %s" % (len(classes), JAVA8, PREMAIN))


# ------------------------------------------------------------- the releases on GitHub, and their notes
class Runner(Protocol):
    """gh(), or what stands in for it in a test."""
    def __call__(self, args: list[str], save: str = "") -> str: ...


def gh(args: list[str], save: str = "") -> str:
    """Run the gh CLI and return what it printed; a failure stops the job with gh's own words. save: a
    file that gets it instead, byte for byte ("" is returned): an artifact is no text."""
    with open(save, "wb") if save else contextlib.nullcontext(subprocess.PIPE) as printed:
        r = subprocess.run(["gh"] + args, stdout=printed, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        fail("gh %s failed: %s" % (" ".join(args[:3]), (r.stderr or r.stdout or "").strip()))
    return r.stdout or ""


def save_artifact(repo: str, number: int, path: str, run: Runner) -> None:
    """The zip GitHub makes of an artifact's files, by the artifact's own id."""
    run(["api", "repos/%s/actions/artifacts/%d/zip" % (repo, number)], path)


def _version_key(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", v)[:4])


def is_dev_release(rel: dict[str, Any]) -> bool:
    """A release publish-dev made, and the only kind it may replace or delete: a pre-release with
    a dev tag (v0.9.0-dev.57). A stable release is never one, whatever else it says."""
    return bool(rel.get("prerelease")) and bool(DEV_TAG.match(str(rel.get("tag_name") or "")))


def published_stable(releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stable releases players can have, the newest version first."""
    out = [r for r in releases if not r.get("draft") and not r.get("prerelease")
           and STABLE_TAG.match(str(r.get("tag_name") or ""))]
    return sorted(out, key=lambda r: _version_key(r["tag_name"]), reverse=True)


def published_dev(releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The development builds players can have, the newest version first (by version, not by date)."""
    return sorted((r for r in releases if is_dev_release(r) and not r.get("draft")),
                  key=lambda r: _version_key(r["tag_name"]), reverse=True)


def to_prune(releases: list[dict[str, Any]], keep: int) -> list[str]:
    """The tags of the published dev pre-releases past the newest keep."""
    return [r["tag_name"] for r in published_dev(releases)[max(1, keep):]]


# Bytes of the changelog a pre-release's notes carry. "Unreleased" is already about 45000 characters, so
# the cut must leave it whole; GitHub allows 125000 characters, and one argument of gh holds 128 KiB.
NOTES_MOST = 100000


def unreleased_changes(changelog: str) -> str:
    """What CHANGELOG.md lists under "Unreleased": the changes since the last stable release. The
    updater's window shows a release's notes when the changelog on master has no entry for its
    version, and a dev build never has one there. "" when there is nothing (or no file)."""
    try:
        with open(changelog, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError:
        return ""
    for section in re.split(r"(?m)(?=^##[ \t]+)", text):
        found = re.match(r"##[ \t]+\[?Unreleased\]?[ \t]*\r?\n", section, re.I)
        if found:
            return section[found.end():].strip()
    return ""


def cut_notes(changes: str) -> str:
    """The changes, cut between two lines when they are more than a release's notes should carry."""
    changes = changes.strip()
    if len(changes.encode("utf-8")) > NOTES_MOST:
        changes = changes.encode("utf-8")[:NOTES_MOST].decode("utf-8", "ignore")
        changes = (changes[:changes.rfind("\n")] if "\n" in changes else changes).rstrip() + "\n\n\u2026"
    return changes


def dev_notes(version: str, sha: str, branch: str = "dev", changes: str = "") -> str:
    notes = ("Development build %s of Uncle Farmer, built by CI from the %s branch at %s.\n\n"
             "Not a stable release: it has the newest changes and can break. Only copies set to the Dev "
             "release channel (Settings, Updates) are offered it." % (version, branch, sha[:7]))
    if changes.strip():
        notes += "\n\nChanges since the last stable release:\n\n" + cut_notes(changes)
    return notes


def warn(why: str) -> None:
    """A GitHub Actions warning line (shown on the run's summary page); the job goes on."""
    print("::warning::%s" % why if os.environ.get("GITHUB_ACTIONS") else "warning: %s" % why, flush=True)


def notice(why: str) -> None:
    """A GitHub Actions notice line (shown on the run's summary page)."""
    print("::notice::%s" % why if os.environ.get("GITHUB_ACTIONS") else "note: %s" % why, flush=True)


def checked_repo(zip_path: str, sha: str, repo: str | None) -> str:
    """The repository to publish to, once it, the commit and the zip are what publishing needs."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY") or ""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        fail("no repository to publish to (GITHUB_REPOSITORY): %r" % repo)
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        fail("not a commit sha: %r" % sha)
    if not os.path.isfile(zip_path):
        fail("no built zip at %s" % zip_path)
    return repo


def staged(zip_path: str, asset: str) -> tuple[str, str]:
    """(the zip under its published name, with its .sha256 beside it, in a new folder; its SHA-256)."""
    folder = os.path.join(os.path.dirname(os.path.abspath(zip_path)), "publish")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder)
    upload = os.path.join(folder, asset)
    shutil.copyfile(zip_path, upload)
    digest = write_checksum(upload)
    if digest != sha256_of(zip_path):
        fail("the copy to publish isn't the built zip")
    return upload, digest


DRAFT_TRIES, DRAFT_WAIT = 5, 3.0        # reading the new draft back: GitHub's list can lag a little


def _releases(repo: str, run: Runner) -> list[dict[str, Any]]:
    """The newest hundred releases, drafts included (only a token that may write sees those)."""
    return json.loads(run(["api", "repos/%s/releases?per_page=100" % repo]) or "[]")


def is_published(tag: str, releases: list[dict[str, Any]]) -> bool:
    return any(r.get("tag_name") == tag and not r.get("draft") for r in releases)


def drafts_of(tag: str, releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in releases if r.get("draft") is True and r.get("tag_name") == tag]


def remove_drafts(tag: str, repo: str, run: Runner, chosen: Callable[[int], bool]) -> None:
    """Delete the chosen drafts of this version, each by its own number: a tag's name could stand for a
    published release. The list is read again right before, in case one was just published."""
    for rel in drafts_of(tag, _releases(repo, run)):
        if chosen(rel["id"]):
            print("== removing a draft of %s" % tag, flush=True)
            run(["api", "--method", "DELETE", "repos/%s/releases/%d" % (repo, rel["id"])])


def name_left_drafts(tag: str, repo: str, run: Runner) -> None:
    """After a failure: say which drafts of this version are still there. They are another run's."""
    for rel in drafts_of(tag, _releases(repo, run)):
        warn("another draft of %s is still on GitHub, made earlier from commit %s: %s. It is not this build: don't "
             "publish it without checking which one it is" % (
                 tag, str(rel.get("target_commitish") or "?")[:7], rel.get("html_url") or "see the Releases page"))


# How update_keys.py makes KEYS out of its entries: the only computed value literal_keys() understands
_KEYS_FILTER = ast.dump(ast.parse('[key for key in _ENTRIES if key["public_key"]]', mode="eval").body)
_KEY_TEXTS = {"key_id", "public_key", "role", "valid_from", "valid_until"}


def _literal(node: ast.expr | None, names: dict[str, object]) -> object:
    """The value of an expression made of texts, lists, objects and names already given such a value;
    ValueError for any other."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.List):
        return [_literal(item, names) for item in node.elts]
    if isinstance(node, ast.Dict):
        return {_literal(key, names): _literal(value, names) for key, value in zip(node.keys, node.values)}
    if isinstance(node, ast.ListComp) and ast.dump(node) == _KEYS_FILTER:
        entries = cast(list[dict[str, object]], names["_ENTRIES"])
        return [key for key in entries if key["public_key"]]
    raise ValueError("line %d is not a plain value" % getattr(node, "lineno", 0))


def _is_key(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    texts = cast(dict[object, object], entry)
    return (_KEY_TEXTS <= texts.keys() <= _KEY_TEXTS | {"channel"}
            and all(isinstance(value, str) for value in texts.values()))


def literal_keys(source: str) -> list[update_keys.TrustedKey]:
    """The KEYS of an update_keys.py's text, read without running it: a tag can be moved to anything,
    and this may run beside a token that can publish, or on the PC of whoever holds a key. An error
    for a file written in any way but update_keys.py's own (a test keeps the two together)."""
    names: dict[str, object] = {}
    for node in ast.parse(source.removeprefix("\ufeff")).body:      # (a byte order mark, from some editors)
        if isinstance(node, (ast.ImportFrom, ast.FunctionDef, ast.ClassDef)) or (
                isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(
            node, ast.AnnAssign) else []
        if len(targets) != 1 or not isinstance(targets[0], ast.Name) or targets[0].id in names:
            raise ValueError("line %d is not a plain value given to a new name" % node.lineno)
        names[targets[0].id] = _literal(cast(ast.Assign | ast.AnnAssign, node).value, names)
    keys = names.get("KEYS")
    if not isinstance(keys, list) or not all(_is_key(entry) for entry in cast(list[object], keys)):
        raise ValueError("it has no list of keys named KEYS")
    return cast(list[update_keys.TrustedKey], keys)


def keys_at(ref: str, repo: str, run: Runner) -> list[update_keys.TrustedKey]:
    """The signing keys held by the copies built from this tag or commit: the KEYS of its own
    update_keys.py; [] for a version from before there was one."""
    listing: list[dict[str, Any]] = json.loads(run(["api", "repos/%s/contents/unclefarmer?ref=%s" % (repo, ref)]))
    if not any(f.get("name") == "update_keys.py" for f in listing):
        return []
    source = run(["api", "repos/%s/contents/unclefarmer/update_keys.py?ref=%s" % (repo, ref),
                  "-H", "Accept: application/vnd.github.raw+json"])
    try:
        return literal_keys(source)
    except (ValueError, KeyError, TypeError, SyntaxError, RecursionError) as e:
        fail("the keys in update_keys.py of %s can't be read, so nobody can tell what its copies accept: %s. Was that "
             "tag moved?" % (ref, e))
        return []


@dataclass(frozen=True)
class Build:
    """A release's zip as its run on dev or master left it, with what its build-info.json says."""
    zip_path: str
    version: str
    sha: str
    repo: str
    info: dict[str, Any]
    run_id: str             # the run on GitHub that is said to have built it
    sha256: str = ""        # the zip's, from the build job; "" by hand: the run's artifact is asked for

    @property
    def channel(self) -> str:
        return "dev" if DEV_VERSION.match(self.version) else "master"

    @property
    def tag(self) -> str:
        return "v" + self.version

    @property
    def asset(self) -> str:
        return "UncleFarmer-%s.zip" % self.version


def refused_by_copies_of(rel: dict[str, Any], build: Build, manifest: bytes, signature: bytes, run: Runner,
                         folder: str) -> str:
    """Why the copies of this published version would refuse the new release, "" when they take it.
    They hold the keys of their own update_keys.py and remember the release they were updated with.
    (The first copies with a key for development builds only warn: they count as refusing too.)"""
    from unclefarmer import update_trust
    tag = str(rel["tag_name"])
    keys = keys_at(tag, build.repo, run)
    if not update_trust.must_be_signed(keys, build.channel):
        return ""                    # they don't check the releases of this channel
    name, state = MANIFEST_NAME % tag[1:], update_trust.State()
    theirs_channel = "dev" if is_dev_release(rel) else "master"
    if any(a.get("name") == name for a in rel.get("assets", [])):
        run(["release", "download", tag, "--repo", build.repo, "--pattern", name, "--dir", folder, "--clobber"])
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            theirs = json.load(f)
        state = update_trust.State({theirs_channel: update_trust.Seen(theirs["sequence"], theirs["version"])},
                                   frozenset(theirs.get("revoked_keys", [])))
    now = time.time()
    try:
        update_trust.verify(manifest, signature, keys=keys, state=state, version=build.version, channel=build.channel,
                            asset=build.asset, local_time=now, server_time=now, installed=tag[1:])
    except update_trust.TrustError as e:
        return str(e)
    return ""


def check_older_copies(build: Build, releases: list[dict[str, Any]], manifest: bytes, signature: bytes, run: Runner,
                       folder: str, strand: bool) -> None:
    """Stop when the copies of the channel's newest release would refuse this one (strand, by hand
    only: say it and go on); say it about older versions, whose copies would jump to it, and about the
    other channel's, whose copies take it once their player changes the channel."""
    stable, dev = published_stable(releases), published_dev(releases)
    own, others = (dev, stable) if build.channel == "dev" else (stable, dev)
    lost: dict[str, list[str]] = {}
    for rel in own + others:
        why = refused_by_copies_of(rel, build, manifest, signature, run, folder)
        if why and rel in own[:1] and not strand:
            fail("nothing is published or drafted: every copy of %s, the newest of its channel, would refuse %s: %s If "
                 "its signing key is new, those copies don't have it yet: sign this build by hand, with the backup key "
                 "or with the old key and the new one (docs/UPDATER_SIGNING.md)" % (rel["tag_name"], build.version, why))
        if why:
            lost.setdefault(why, []).append(rel["tag_name"])
    if lost:
        warn("the copies of these versions would refuse %s, and stay without updates: %s To let them update, sign a "
             "build by hand, with the backup key or with the old key and the new one, before it is published "
             "(docs/UPDATER_SIGNING.md)" % (build.version, "; ".join(
                 "%s (%s)" % (", ".join(tags), why) for why, tags in lost.items())))
    above = [r["tag_name"] for r in dev if _version_key(r["tag_name"]) > _version_key(build.version)]
    if above and build.channel == "master":
        warn("these development builds count as newer than %s, so their copies are not offered it: %s. The version is "
             "only changed on the release's own branch (CONTRIBUTING.md, \"Releasing\")"
             % (build.version, ", ".join(above)))


def check_tag(build: Build, run: Runner) -> None:
    """A tag of that name that is already there must be this commit: publishing would not move it."""
    for ref in json.loads(run(["api", "repos/%s/git/matching-refs/tags/%s" % (build.repo, build.tag)]) or "[]"):
        if ref["ref"] == "refs/tags/" + build.tag and ref["object"]["sha"] != build.sha:
            fail("the tag %s already exists on another commit (%s): nothing is published or drafted"
                 % (build.tag, ref["object"]["sha"]))


def stable_notes(version: str, changelog: str) -> str:
    """The version's section of CHANGELOG.md, or its "Unreleased" one, said in a warning."""
    from unclefarmer import updater
    try:
        with open(changelog, encoding="utf-8-sig") as f:
            section = updater.changelog_section(f.read(), version)
    except OSError:
        section = None
    if section is not None:
        changes = section.partition("\n")[2].strip()
        notes = cut_notes(changes)
        if notes != changes:
            warn("the section of %s in CHANGELOG.md is too long for a release: the notes of the draft are cut. Shorten "
                 "them before publishing it" % version)
        return notes or "Uncle Farmer " + version
    warn("CHANGELOG.md has no section for %s: check the notes of the draft before publishing it" % version)
    return cut_notes(unreleased_changes(changelog)) or "Uncle Farmer " + version


def check_draft(build: Build, files: list[str], there: set[int], run: Runner) -> dict[str, Any]:
    """The draft as GitHub shows it, once it holds exactly these files, whole, and an updater would
    pick the zip and its signature out of it. there: the releases from before, which are not it."""
    from unclefarmer import updater
    tag, repo = build.tag, build.repo
    found: list[dict[str, Any]] = []
    for attempt in range(DRAFT_TRIES):
        if attempt:
            time.sleep(DRAFT_WAIT)
        found = [rel for rel in drafts_of(tag, _releases(repo, run)) if rel["id"] not in there]
        if found:
            break
    if len(found) != 1:
        fail("%d new drafts of %s are on GitHub instead of one" % (len(found), tag))
    there = {str(a.get("name")): a for a in found[0].get("assets", [])}
    if sorted(there) != sorted(os.path.basename(f) for f in files):
        fail("the draft of %s holds %s" % (tag, ", ".join(sorted(there)) or "no file"))
    for path in files:
        asset = there[os.path.basename(path)]
        digest = str(asset.get("digest") or "").lower()
        if asset.get("size") != os.path.getsize(path) or digest not in ("", "sha256:" + sha256_of(path)):
            fail("%s didn't reach the draft of %s whole" % (asset["name"], tag))
    pick = updater._dev if build.channel == "dev" else updater._stable  # pyright: ignore[reportPrivateUsage]
    seen, wanted = pick({**found[0], "draft": False}), int(MANIFEST_NAME % build.version in there)
    if seen is None or [len(seen.get("manifests", [])), len(seen.get("signatures", []))] != [wanted, wanted]:
        fail("an updater wouldn't find the%s zip in the draft of %s" % (" signed" if wanted else "", tag))
    return found[0]


def make_draft(build: Build, files: list[str], title: str, notes: str, there: set[int], run: Runner,
               *more: str) -> dict[str, Any]:
    """Make the draft of this release with these files and check it, or take it away again. there: the
    numbers of the releases that were on GitHub before, which are not this one: also those just deleted,
    since GitHub's list can still show them for a moment. Returns it."""
    path = os.path.join(os.path.dirname(files[0]), "notes.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(notes)
    print("== making the draft of %s" % build.tag, flush=True)
    try:
        # the notes in a file: Windows takes no command line as long as they can be
        run(["release", "create", build.tag, *files, "--repo", build.repo, "--target", build.sha, "--draft", *more,
             "--title", title, "--notes-file", path])
        return check_draft(build, files, there, run)
    except (Exception, SystemExit):
        # gh leaves a draft whose files didn't all arrive; one that was there before is not this one
        remove_drafts(build.tag, build.repo, run, lambda number: number not in there)
        raise


def read_build_info(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as f:
            return dict(json.load(f))
    except (OSError, ValueError, TypeError) as e:
        fail("can't read %s: %s" % (path, e))
        return {}


# the workflow that builds the releases: its run numbers are the sequence numbers of the signatures
WORKFLOW = ".github/workflows/ci.yml"
RUN_EVENTS = ("push", "workflow_dispatch")      # never pull_request: a fork's branch can be called dev or master too


def info_beside(zip_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(zip_path)), "build-info.json")


def the_build(channel: str, zip_path: str, run_id: str, version: str = "", sha: str = "", repo: str | None = None,
              sha256: str = "") -> Build:
    """The build in hand, of this channel; whatever isn't given is read from the build-info.json beside
    the zip."""
    info = read_build_info(info_beside(zip_path))
    version, sha = version or str(info.get("release_version")), sha or str(info.get("commit"))
    shape, kind, example = SHAPES[channel]
    if not shape.match(version):
        fail("not the version of %s: %r (%s)" % (kind, version, example))
    repo = checked_repo(zip_path, sha, repo)
    run_id = run_id or os.environ.get("GITHUB_RUN_ID") or ""
    if not re.fullmatch(r"[0-9]+", run_id):
        fail("which run on %s built it? --run takes the run's id (the number in its address), not %r"
             % (channel, run_id))
    return Build(zip_path, version, sha, repo, info, run_id, sha256)


def _run_number(build: Build, run: Runner) -> int:
    """The number of the run, once GitHub says that it is a run of this repository's own workflow on
    the channel's branch, for the build's commit. A pull request from a fork can have a branch of the
    same name."""
    got: dict[str, Any] = json.loads(run(["api", "repos/%s/actions/runs/%s" % (build.repo, build.run_id)]))

    def owner(name: str) -> str:
        return str((got.get(name) or {}).get("full_name") or "").lower()
    facts = {"repository": (owner("repository"), (build.repo.lower(),)),
             "source repository": (owner("head_repository"), (build.repo.lower(),)),
             "workflow": (str(got.get("path")).split("@")[0], (WORKFLOW,)),
             "event": (got.get("event"), RUN_EVENTS), "branch": (got.get("head_branch"), (build.channel,)),
             "commit": (got.get("head_sha"), (build.sha,))}
    for name, (found, wanted) in facts.items():
        if found not in wanted:
            fail("the run %s did not build this release: its %s is %r, not %s. Nothing of it is signed, drafted or "
                 "published" % (build.run_id, name, found, " or ".join(wanted)))
    return int(got["run_number"])


def zips_of_the_run(build: Build, run: Runner) -> list[str]:
    """The SHA-256 of the build's zip in each artifact of its name that the run still holds: one for each
    time the build job ran."""
    name = zip_name("development" if build.channel == "dev" else "production", build.version, build.sha)
    listed: dict[str, Any] = json.loads(run(["api", "repos/%s/actions/runs/%s/artifacts?name=%s&per_page=100" % (
        build.repo, build.run_id, name[:-len(".zip")])]))
    sums: list[str] = []
    with tempfile.TemporaryDirectory() as folder:
        for artifact in listed["artifacts"]:
            if artifact.get("expired"):
                continue
            path = os.path.join(folder, "%d.zip" % artifact["id"])
            save_artifact(build.repo, artifact["id"], path, run)
            with contextlib.suppress(zipfile.BadZipFile, KeyError), zipfile.ZipFile(path) as z, z.open(name) as f:
                sums.append(hashlib.file_digest(f, "sha256").hexdigest())
    return sums


def confirmed_number(build: Build, run: Runner = gh) -> int:
    """The run's number, the only sequence number its release may be signed with, once GitHub confirms
    that this run on dev or master built this very zip."""
    number = _run_number(build, run)
    if (str(build.info.get("workflow_run_id")), str(build.info.get("workflow_run_number"))) != (
            build.run_id, str(number)):
        fail("build-info.json beside the zip is not of the run %s (number %d)" % (build.run_id, number))
    digest = sha256_of(build.zip_path)
    theirs = [build.sha256.lower()] if build.sha256 else zips_of_the_run(build, run)
    if digest not in theirs:
        fail("the zip is not the one the run %s built (SHA-256 %s, the run's %s)"
             % (build.run_id, digest, ", ".join(theirs) or "none"))
    return number


# what to do instead of publishing a version a second time
INSTEAD = {"dev": "A new development build needs a new run",
           "master": "A new stable release needs a new version"}


def number_to_sign(build: Build, run: Runner = gh) -> int:
    """confirmed_number(), for a version that isn't published yet: its files are never replaced."""
    if is_published(build.tag, _releases(build.repo, run)):
        fail("%s is already published: its files must not change. %s" % (
            build.tag, INSTEAD["master"] if build.channel == "master" else
            "To sign this development build by hand, delete its pre-release first (docs/UPDATER_SIGNING.md)"))
    return confirmed_number(build, run)


def _may_go_on(build: Build, releases: list[dict[str, Any]]) -> bool:
    """False, said, when this version is already published; stops when a newer one is."""
    if is_published(build.tag, releases):
        notice("%s is already published: nothing is made or changed. %s" % (build.tag, INSTEAD[build.channel]))
        return False
    published = published_dev(releases) if build.channel == "dev" else published_stable(releases)
    if published and _version_key(published[0]["tag_name"]) > _version_key(build.version):
        fail("%s is already published: no copy would be offered %s" % (published[0]["tag_name"], build.version))
    return True


def refuse_to_replace(rel: dict[str, Any], build: Build, number: int, keys: list[update_keys.TrustedKey],
                      run: Runner) -> None:
    """Stop when this earlier draft must not be replaced: it is of a later run, or was signed by hand
    (CI signs with the stable key and nothing else). One without a whole signature may go, and so may
    any of a development build: nobody publishes those, a job that was stopped left it."""
    if build.channel == "dev":
        return
    there = {a.get("name"): a for a in rel.get("assets", [])}
    names = [name % build.version for name in (MANIFEST_NAME, SIGNATURE_NAME)]
    if any(name not in there for name in names):
        return
    manifest, signature = (run(["api", "repos/%s/releases/assets/%d" % (build.repo, there[name]["id"]),
                                "-H", "Accept: application/octet-stream"]) for name in names)
    try:
        sequence = int(json.loads(manifest)["sequence"])
        signers = sorted({str(entry["key_id"]) for entry in json.loads(signature)["signatures"]})
    except (ValueError, KeyError, TypeError):
        return
    if sequence > number:
        fail("no draft is made: the draft of %s that is on GitHub is of a later run (number %d, this one is %d), and is "
             "left there" % (build.tag, sequence, number))
    own = {k["key_id"] for k in keys if k["role"] == "primary"}
    if len(signers) != 1 or signers[0] not in own:
        fail("no draft is made: the draft of %s that is on GitHub was signed by hand (%s), and is left there. To make "
             "a new one, delete that draft on the Releases page first" % (build.tag, ", ".join(signers)))


def make_way(build: Build, number: int, keys: list[update_keys.TrustedKey], run: Runner) -> set[int] | None:
    """Take away the earlier drafts of this version that may be replaced. GitHub is asked again before
    and after: None when the version was published meanwhile, else the numbers of the releases seen, the
    deleted ones included."""
    releases = _releases(build.repo, run)
    there = {rel["id"] for rel in releases}
    if not _may_go_on(build, releases):
        return None
    for rel in drafts_of(build.tag, releases):
        refuse_to_replace(rel, build, number, keys, run)
    judged = {rel["id"] for rel in drafts_of(build.tag, releases)}
    if judged:
        remove_drafts(build.tag, build.repo, run, judged.__contains__)
    releases = _releases(build.repo, run)
    return there | {rel["id"] for rel in releases} if _may_go_on(build, releases) else None


def taken_by_players(build: Build, upload: str, digest: str, signature_dir: str, keys: list[update_keys.TrustedKey],
                     releases: list[dict[str, Any]], run: Runner, strand: bool) -> tuple[int, list[str]]:
    """Take the zip and its signature as players' copies will, and stop, with nothing changed on
    GitHub, when one that matters would refuse them or when the build is not what it says. keys: the
    build's own. Returns the number of its run and the two files of its signature."""
    import verify_release
    version = build.version
    wanted = {"release_version": version, "commit": build.sha, "channel": build.channel, "sha256": digest}
    if any(build.info.get(name) != value for name, value in wanted.items()):
        fail("%s describes another build than %s at %s" % (info_beside(build.zip_path), version, build.sha))
    number = confirmed_number(build, run)
    signed = [os.path.join(signature_dir, name % version) for name in (MANIFEST_NAME, SIGNATURE_NAME)]
    print("== taking %s as a player's copy does" % version, flush=True)
    try:
        manifest, signature = (verify_release.read(path) for path in signed)
        verify_release.check_as_installed(upload, manifest, signature, keys)
    except verify_release.Problem as e:
        fail("nothing is published or drafted: a player's copy would refuse %s: %s" % (version, e))
        raise
    if json.loads(manifest)["sequence"] != number:
        fail("nothing is published or drafted: %s is signed with the number %s, and its run's is %d. Copies would "
             "refuse what comes after a wrong one: sign it again" % (version, json.loads(manifest)["sequence"], number))
    check_older_copies(build, releases, manifest, signature, run, os.path.dirname(upload), strand)
    check_tag(build, run)
    return number, signed


# ------------------------------------------------------------------------------- publish-dev
def unsigned_dev(build: Build, releases: list[dict[str, Any]], run: Runner) -> set[int]:
    """Before a development build goes out without a signature, its version listing no key for them:
    stop when the newest copies out there want one, then take away the pre-release and the drafts of
    this same run. Returns the numbers of the releases seen, the deleted ones included."""
    from unclefarmer import update_trust
    for rel in published_dev(releases)[:1]:
        if update_trust.must_be_signed(keys_at(rel["tag_name"], build.repo, run), "dev"):
            fail("nothing is published: unclefarmer/update_keys.py lists no key for development builds, and the copies "
                 "of %s refuse one that isn't signed. List the key again" % rel["tag_name"])
    if is_published(build.tag, releases):
        print("== replacing the earlier %s" % build.tag, flush=True)
        run(["release", "delete", build.tag, "--repo", build.repo, "--cleanup-tag", "--yes"])
    remove_drafts(build.tag, build.repo, run, lambda number: True)
    return {rel["id"] for rel in releases + _releases(build.repo, run)}


def publish_draft(build: Build, draft: dict[str, Any], run: Runner) -> dict[str, Any]:
    """Make the checked draft of a development build a pre-release, or take it away."""
    try:
        got: dict[str, Any] = json.loads(run([
            "api", "--method", "PATCH", "repos/%s/releases/%d" % (build.repo, draft["id"]), "-F", "draft=false",
            "-F", "prerelease=true", "-f", "make_latest=false"]))
        if got.get("draft") or not is_dev_release(got):
            fail("%s didn't come out as a dev pre-release" % build.tag)
    except (Exception, SystemExit):
        remove_drafts(build.tag, build.repo, run, lambda number: number == draft["id"])
        raise
    return got


def prune_dev(build: Build, releases: list[dict[str, Any]], keep: int, run: Runner) -> None:
    """Delete the dev pre-releases past the newest keep, with their tags, and the drafts that stopped
    jobs left of older builds (by their number: they have no tag yet)."""
    for rel in releases:
        if rel.get("draft") and is_dev_release(rel) and _version_key(rel["tag_name"]) < _version_key(build.version):
            print("== removing an unfinished draft of %s" % rel["tag_name"], flush=True)
            run(["api", "--method", "DELETE", "repos/%s/releases/%d" % (build.repo, rel["id"])])
    for old in to_prune(releases, keep):
        if old != build.tag:
            print("== removing the old dev build %s" % old, flush=True)
            run(["release", "delete", old, "--repo", build.repo, "--cleanup-tag", "--yes"])


def publish_dev(build: Build, signature_dir: str = "", keep: int = DEV_KEEP, run: Runner = gh,
                strand: bool = False) -> str:
    """Publish one development build as a pre-release (see the module notes). Returns the tag."""
    releases = _releases(build.repo, run)
    if any(r.get("tag_name") == build.tag and not r.get("draft") and not is_dev_release(r) for r in releases):
        fail("%s exists and is not a dev pre-release: left alone" % build.tag)
    keys = keys_at(build.sha, build.repo, run)
    must_sign = update_keys.names_signer(keys, "dev")
    if must_sign and not _may_go_on(build, releases):
        prune_dev(build, releases, keep, run)       # what the run that published it may not have finished
        return build.tag
    upload, digest = staged(build.zip_path, build.asset)
    signed: list[str] = []
    if must_sign:
        number, signed = taken_by_players(build, upload, digest, signature_dir, keys, releases, run, strand)
        there = make_way(build, number, keys, run)
    else:
        there = unsigned_dev(build, releases, run)
    if there is None:
        return build.tag
    notes = dev_notes(build.version, build.sha, changes=unreleased_changes(os.path.join(ROOT, "CHANGELOG.md")))
    draft = make_draft(build, [upload, upload + ".sha256", *signed],
                       "Uncle Farmer %s (development build)" % build.version, notes, there, run, "--prerelease")
    got = publish_draft(build, draft, run)
    print("published %s: %s, %s, sha256 %s" % (build.tag, build.asset, "signed" if signed else "unsigned", digest),
          flush=True)
    prune_dev(build, [r for r in releases if r.get("tag_name") != build.tag] + [got], keep, run)
    return build.tag


# ------------------------------------------------------------------------------- draft-stable
def draft_stable(build: Build, signature_dir: str, run: Runner = gh, strand: bool = False) -> str:
    """Make the draft of a stable release (see the module notes). Returns its tag, "" when the
    version is already published."""
    try:
        return _draft_stable(build, signature_dir, run, strand)
    except (Exception, SystemExit):
        with contextlib.suppress(Exception, SystemExit):        # what stopped it is what must be said
            name_left_drafts(build.tag, build.repo, run)
        raise


def _draft_stable(build: Build, signature_dir: str, run: Runner, strand: bool) -> str:
    releases = _releases(build.repo, run)
    if not _may_go_on(build, releases):
        return ""
    upload, digest = staged(build.zip_path, build.asset)
    keys = keys_at(build.sha, build.repo, run)
    number, signed = taken_by_players(build, upload, digest, signature_dir, keys, releases, run, strand)
    notes = stable_notes(build.version, os.path.join(ROOT, "CHANGELOG.md"))
    there = make_way(build, number, keys, run)
    if there is None:
        return ""
    make_draft(build, [upload, upload + ".sha256", info_beside(build.zip_path), *signed],
               "Uncle Farmer " + build.version, notes, there, run)
    notice("the draft of %s is ready, signed and checked. Players see nothing until someone publishes it" % build.tag)
    return build.tag


def say_published(version: str, repo: str | None = None, run: Runner = gh) -> bool:
    """is-published: whether v<version> is out already, also for the workflow (published=yes or no)."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY") or ""
    channel = next((name for name, (shape, _kind, _example) in SHAPES.items() if shape.match(version)), "")
    if not channel or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        fail("not a release's version (%r), or no repository (%r)" % (version, repo))
    # (while dev builds are not signed, one replaces the pre-release of its own run: publish_dev)
    published = (channel == "master" or update_keys.lists_dev_key()) and is_published("v" + version, _releases(repo, run))
    if published:
        notice("v%s is already published: this build is not signed and nothing changes. %s"
               % (version, INSTEAD[channel]))
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as f:
            f.write("published=%s\n" % ("yes" if published else "no"))
    return published


def fetch(number: str, out: str, repo: str | None = None, run: Runner = gh) -> None:
    """Unpack into out the artifact of this id, which the job that uploaded it gave."""
    repo = repo or os.environ.get("GITHUB_REPOSITORY") or ""
    if not re.fullmatch(r"[0-9]+", number) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        fail("not an artifact's id (%r), or no repository (%r)" % (number, repo))
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "artifact.zip")
        save_artifact(repo, int(number), path, run)
        try:
            with zipfile.ZipFile(path) as z:
                z.extractall(out)
                names = z.namelist()
        except zipfile.BadZipFile as e:
            fail("the artifact %s didn't come whole: %s" % (number, e))
            return
    print("fetched the artifact %s: %s" % (number, ", ".join(names)), flush=True)


def leftover_draft(repo: str | None = None, run: Runner = gh) -> None:
    """name_left_drafts() for the version in this checkout; nothing while stable releases aren't signed."""
    from unclefarmer import __version__
    if update_keys.lists_stable_key():
        name_left_drafts("v" + __version__, repo or os.environ.get("GITHUB_REPOSITORY") or "", run)


def _add_release_arguments(command: argparse.ArgumentParser, signed: bool) -> None:
    """What publish-dev and draft-stable are told of the build. signed: it always needs a signature."""
    command.add_argument("--zip", required=True, help="the built zip, with its build-info.json beside it")
    command.add_argument("--signature-dir", required=signed, default="", help="where the manifest and signature are")
    command.add_argument("--run", default="", help="the id of the run that built the zip (default: GITHUB_RUN_ID)")
    command.add_argument("--sha256", default="", help="the zip's SHA-256 as the build job gave it (default: the run's "
                                                      "artifact is fetched and compared)")
    command.add_argument("--version", default="", help="default: the one of build-info.json")
    command.add_argument("--sha", default="", help="the built commit (default: the one of build-info.json)")
    command.add_argument("--repo", default="", help="owner/name (default: GITHUB_REPOSITORY)")
    command.add_argument("--strand-older-copies", action="store_true",
                         help="by hand, once every signing key is lost: go on although the copies of the published "
                              "versions will refuse it")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build, zip, check, describe and checksum")
    b.add_argument("--type", required=True, choices=sorted(TYPES))
    b.add_argument("--out", default=os.path.join(ROOT, "dist", "ci"))
    v = sub.add_parser("verify-agent", help="check a built agent jar")
    v.add_argument("jar")
    p = sub.add_parser("publish-dev", help="check a dev build and publish it as a GitHub pre-release (CI on dev)")
    _add_release_arguments(p, signed=False)
    p.add_argument("--keep", type=int, default=DEV_KEEP)
    d = sub.add_parser("draft-stable", help="check a signed stable release and make its draft (CI on master)")
    _add_release_arguments(d, signed=True)
    i = sub.add_parser("is-published", help="say whether this version is published already (CI)")
    i.add_argument("--version", required=True)
    sub.add_parser("leftover-draft", help="name the drafts of this version left on GitHub (CI on master, after a failure)")
    f = sub.add_parser("fetch", help="unpack an artifact of a run, by its id (CI)")
    f.add_argument("--id", required=True, help="the artifact's id: the last number of its address")
    f.add_argument("--out", required=True, help="the folder to unpack it into")
    f.add_argument("--repo", default="", help="owner/name (default: GITHUB_REPOSITORY)")
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build(a.type, os.path.abspath(a.out))
    elif a.cmd == "publish-dev":
        publish_dev(the_build("dev", a.zip, a.run, a.version, a.sha, a.repo, a.sha256), a.signature_dir, a.keep,
                    strand=a.strand_older_copies)
    elif a.cmd == "draft-stable":
        draft_stable(the_build("master", a.zip, a.run, a.version, a.sha, a.repo, a.sha256), a.signature_dir,
                     strand=a.strand_older_copies)
    elif a.cmd == "is-published":
        say_published(a.version)
    elif a.cmd == "leftover-draft":
        leftover_draft()
    elif a.cmd == "fetch":
        fetch(a.id, a.out, a.repo)
    else:
        verify_agent(a.jar)


if __name__ == "__main__":
    main()
