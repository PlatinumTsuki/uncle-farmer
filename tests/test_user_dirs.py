"""Every test works in folders of its own (conftest's user_dirs): none writes into the app's own folders (the
checkout's, when the bot runs from the source), so a test never overwrites a developer's data and two tests that
run together never replace or remove the same real file."""

from __future__ import annotations

import os

from unclefarmer import paths, stats


def test_no_test_works_in_the_apps_own_folders() -> None:
    mine = {"results": stats.RESULTS, "logs": paths.LOGS, "plans": paths.PLANS, "scripts": paths.SCRIPTS,
            "profiles": paths.PROFILES, "market": paths.MARKET, "settings.json": paths.SETTINGS}
    for name, path in mine.items():
        assert os.path.abspath(path) != os.path.abspath(os.path.join(paths.APP, name)), name


def test_the_results_folder_is_made_when_a_result_is_written_not_before() -> None:
    assert not os.path.exists(stats.RESULTS)
