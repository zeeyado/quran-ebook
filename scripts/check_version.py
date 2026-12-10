#!/usr/bin/env python3
"""Check the version that the books of this build will carry.

Every book shows the tool's version on its title page and holds it in its
package file. The builder works it out from the git tags of its own tree
when it builds (the rule and its cases: src/quran_ebook/version.py). The
installed package's version is worked out by another tool (hatch-vcs, with
the settings in pyproject.toml) when the package is installed. This check
works the tree's version out, stops the build when it cannot (a shallow
checkout, or a newest version tag that is not of the form v1.2.3,
v1.2.3-beta1), and holds it to the installed package's: on GitHub every run
installs the package afresh, so the two must agree, and a difference means
the two rules differ.

Why it exists: on 2026-12-01 a tag named "test-build-2026-07" was read as
version 7, and every book of a test build said "8.dev46".

On a machine where the package was installed at an older commit, the
installed version is older than the tree's, and this check says so; the
books built there carry the tree's version all the same (since 2026-12-10).

Usage:
    python scripts/check_version.py            # the installed package
    python scripts/check_version.py VERSION    # a version given by hand

Exit code 1 when the two do not agree. Stdlib only.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quran_ebook.version import (  # noqa: E402
    VersionError, describe, installed_version, is_checkout, version_from)


def fail(message: str) -> None:
    print(f"check_version: {message}", file=sys.stderr)
    sys.exit(1)


def agree(version: str, tree: str) -> bool:
    """The same public version, and commits of which one starts the other
    (two tools can shorten a commit to different lengths)."""
    public, _, local = version.partition("+")
    tree_public, _, tree_local = tree.partition("+")
    if public != tree_public:
        return False
    commit, tree_commit = local.split(".")[0], tree_local.split(".")[0]
    if not tree_commit:
        return not commit
    return bool(commit) and (commit.startswith(tree_commit) or tree_commit.startswith(commit))


def main() -> None:
    if len(sys.argv) > 2:
        fail("usage: check_version.py [VERSION]")
    if not is_checkout(ROOT):
        fail(f"{ROOT} is not a git checkout: the version is worked out from its tags")
    try:
        tag, distance, commit, dirty = describe(ROOT)
        tree = version_from(tag, distance, commit, dirty)
    except VersionError as e:
        fail(str(e))
    if len(sys.argv) == 2:
        version, whose = sys.argv[1], "the version given"
    else:
        version, whose = installed_version(), "the installed package"
        if version is None:
            fail("the package quran-ebook is not installed here")
    where = "on it" if distance == 0 else f"{distance} commits back"
    if dirty:
        where += ", with uncommitted changes"
    if not agree(version, tree):
        fail(f"the books of this build will say version {tree} (the newest version tag "
             f"is {tag}, {where}),\n"
             f"  and {whose} says {version}.\n"
             f"  Look for a tag that is not a version but was read as one (git tag -l), "
             f"and at the version settings in pyproject.toml. On a machine the package "
             f"may have been installed at an older commit: pip install -e . installs it again.")
    print(f"version {tree}: as the tags say (the newest version tag is {tag}, {where}); "
          f"{whose} says the same")


if __name__ == "__main__":
    main()
