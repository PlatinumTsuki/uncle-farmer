"""A pretend GitHub for the tests of what CI drafts and publishes (ci_build.py draft-stable and
publish-dev), and the pretend build such a job fetches."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from unclefarmer import update_trust
from unclefarmer.update_keys import TrustedKey

SHA = "0123456789abcdef0123456789abcdef01234567"
RUN, RUN_ID = 740, "49000000740"         # the number of the run that built it, and its id on GitHub


def built(folder: Path, version: str, channel: str = "", extra: str = "") -> str:
    """A build as ci_build.py leaves it: the zip and its build-info.json. channel: what the zip's own
    build.json says, the version's unless given."""
    own = "dev" if "-dev." in version else "master"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / artifact_zip(version)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Uncle Farmer/UncleFarmer.exe", "exe " + version)
        z.writestr("Uncle Farmer/build.json", json.dumps({"version": version, "channel": channel or own}))
        z.writestr("Uncle Farmer/data/x.json", "{}" + extra)
    (folder / "build-info.json").write_text(json.dumps({
        "release_version": version, "channel": own, "commit": SHA, "workflow_run_number": str(RUN),
        "workflow_run_id": RUN_ID, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}), encoding="utf-8")
    return str(path)


def artifact_zip(version: str) -> str:
    return "UncleFarmer-dev-0123456.zip" if "-dev." in version else "UncleFarmer-master-%s-0123456.zip" % version


class FakeGitHub:
    """The gh CLI as those commands use it, for the release of version: the releases there are, the
    update_keys.py of each tag or commit (keys: the new build's), the run that built the zip with its
    artifacts, and every command it was given. trouble spoils the draft being made; before_list[n] is
    done right before the list of releases is read for the n-th time, and the lists whose numbers are in
    ghosts still show what was deleted."""

    def __init__(self, folder: Path, version: str, keys: list[TrustedKey], trouble: str = "",
                 artifact: str = "") -> None:
        self.folder, self.version, self.trouble = folder, version, trouble
        folder.mkdir()
        # the run's artifacts of the build's name, by their id: the zip each holds, "" when it holds none
        self.artifacts: dict[int, str] = {9001: artifact}
        self.expired: set[int] = set()
        self.releases: list[dict[str, Any]] = []
        self.deleted: list[dict[str, Any]] = []
        self.ghosts: set[int] = set()
        self.sources = {SHA: "KEYS = %r" % keys}
        self.tags: dict[str, str] = {}
        self.calls: list[list[str]] = []
        self.number = 100
        self.lag = 0
        self.texts: dict[int, str] = {}          # the files of drafts, by their number
        self.before_list: dict[int, Callable[[], object]] = {}
        self.lists = 0
        self.run: dict[str, Any] = {
            "id": int(RUN_ID), "run_number": RUN, "event": "push", "head_branch": "dev" if "-dev." in version
            else "master", "head_sha": SHA, "path": ".github/workflows/ci.yml", "repository": {"full_name": "o/r"},
            "head_repository": {"full_name": "o/r"}}

    def add_draft(self, *key_ids: str, sequence: int = RUN) -> dict[str, Any]:
        """An earlier draft of this version, signed by these keys."""
        rel = self.add(self.version, draft=True, target_commitish="e" * 40, html_url="https://github.com/o/r/releases/x")
        for name, text in ((update_trust.manifest_name(self.version), json.dumps({"sequence": sequence})),
                           (update_trust.signature_name(self.version),
                            json.dumps({"signatures": [{"key_id": k} for k in key_ids]}))):
            self.number += 1
            self.texts[self.number] = text
            rel["assets"].append({"id": self.number, "name": name})
        return rel

    def add(self, version: str, keys: list[TrustedKey] | None = None, manifest: dict[str, Any] | None = None,
            **over: Any) -> dict[str, Any]:
        """A release; keys: what its copies hold (None: a version from before signing)."""
        self.number += 1
        tag = "v" + version
        rel: dict[str, Any] = {"id": self.number, "tag_name": tag, "draft": False, "prerelease": "-dev." in version,
                               "assets": []}
        if manifest is not None:
            name = update_trust.manifest_name(version)
            (self.folder / name).write_text(json.dumps(manifest), encoding="utf-8")
            rel["assets"].append({"name": name})
        if keys is not None:
            self.sources[tag] = "KEYS = %r" % keys
        rel.update(over)
        self.releases.append(rel)
        return rel

    def __call__(self, args: list[str], save: str = "") -> str:
        self.calls.append(args)
        assert bool(save) == args[1].endswith("/zip"), args
        if args[:2] == ["release", "create"]:
            return self.create(args)
        if args[:2] == ["release", "delete"]:
            assert "--cleanup-tag" in args
            self.releases = [r for r in self.releases if r["draft"] or r["tag_name"] != args[2]]
            return ""
        if args[:2] == ["release", "download"]:
            shutil.copy(self.folder / args[args.index("--pattern") + 1], args[args.index("--dir") + 1])
            return ""
        assert args[0] == "api", args
        if save:
            return self.give_artifact(int(args[1].split("/")[-2]), save)
        if args[1] == "--method":
            return self.change(args[2], int(args[3].rsplit("/", 1)[1]), args[4:])
        return self.read(args[1])

    def give_artifact(self, number: int, save: str) -> str:
        """An artifact as GitHub gives it: a zip of its files, here the build's."""
        assert number not in self.expired
        with zipfile.ZipFile(save, "w") as z:
            z.writestr("build-info.json", "{}")
            if self.artifacts[number]:
                z.write(self.artifacts[number], artifact_zip(self.version))
        return ""

    def fetched(self) -> list[int]:
        """The ids of the artifacts it was asked for."""
        return [int(c[1].split("/")[-2]) for c in self.calls if c[1].endswith("/zip")]

    def change(self, method: str, number: int, fields: list[str]) -> str:
        """DELETE a release, or publish a draft with PATCH, by its number."""
        assert number not in [r["id"] for r in self.deleted], "deleted already: gh fails (404)"
        (rel,) = [r for r in self.releases if r["id"] == number]
        if method == "DELETE":
            self.releases.remove(rel)
            self.deleted.append(rel)
            return ""
        assert method == "PATCH" and fields == ["-F", "draft=false", "-F", "prerelease=true", "-f", "make_latest=false"]
        if self.trouble == "GitHub doesn't publish it":
            raise SystemExit(1)
        rel["draft"] = self.trouble == "it stays a draft"
        return json.dumps(rel)

    def read(self, path: str) -> str:
        assert path.startswith("repos/o/r/"), path
        if "/artifacts?" in path:
            name = artifact_zip(self.version)[:-len(".zip")]
            assert path.endswith("/actions/runs/%s/artifacts?name=%s&per_page=100" % (RUN_ID, name))
            return json.dumps({"total_count": len(self.artifacts), "artifacts": [
                {"id": n, "name": name, "expired": n in self.expired} for n in sorted(self.artifacts, reverse=True)]})
        if "/actions/runs/" in path:
            assert path.endswith("/actions/runs/" + RUN_ID)
            return json.dumps(self.run)
        if "/releases/assets/" in path:
            return self.texts[int(path.rsplit("/", 1)[1])]
        if "/releases?" in path:
            self.lists += 1
            self.before_list.get(self.lists, lambda: None)()
            hidden = self.lag > 0 and any(c[:2] == ["release", "create"] for c in self.calls)
            self.lag -= hidden
            return json.dumps([r for r in self.releases if not (hidden and r.get("made_here"))]
                              + (self.deleted if self.lists in self.ghosts else []))
        if "/contents/unclefarmer?" in path:
            names = ["updater.py"] + (["update_keys.py"] if path.rsplit("=", 1)[1] in self.sources else [])
            return json.dumps([{"name": n} for n in names])
        if "/contents/unclefarmer/update_keys.py?" in path:
            return self.sources[path.rsplit("=", 1)[1]]
        wanted = "refs/tags/" + path.split("/matching-refs/tags/")[1]
        return json.dumps([{"ref": ref, "object": {"sha": sha}} for tag, sha in self.tags.items()
                           if (ref := "refs/tags/" + tag).startswith(wanted)])

    def create(self, args: list[str]) -> str:
        files = args[3:args.index("--repo")]
        base = "https://github.com/o/r/releases/download/%s/" % args[2]
        assets: list[dict[str, Any]] = [
            {"name": os.path.basename(f), "state": "uploaded", "size": os.path.getsize(f),
             "digest": "sha256:" + hashlib.sha256(Path(f).read_bytes()).hexdigest(),
             "browser_download_url": base + os.path.basename(f), "url": base + os.path.basename(f)} for f in files]
        if self.trouble == "a damaged file":
            assets[0]["digest"] = "sha256:" + "0" * 64
        elif self.trouble in ("a missing file", "gh stops halfway"):
            assets.pop()
        elif self.trouble == "a file cut short":
            assets[0].update(size=1, digest=None)
        self.add(args[2][1:], draft="--draft" in args, prerelease="--prerelease" in args, assets=assets, made_here=True)
        if self.trouble == "gh stops halfway":
            raise SystemExit(1)
        return ""

    def changes(self) -> list[list[str]]:
        """The commands that write."""
        return [c for c in self.calls if c[:2] == ["release", "create"] or "--method" in c or c[1] in ("delete", "edit")]

    def drafts(self) -> list[dict[str, Any]]:
        return [r for r in self.releases if r["draft"]]

    def published(self) -> list[str]:
        return [r["tag_name"] for r in self.releases if not r["draft"]]
