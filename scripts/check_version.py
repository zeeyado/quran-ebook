#!/usr/bin/env python3
"""Check the version that the books of this build will carry.

Every book shows the tool's version on its title page and holds it in its
package file. The version is worked out from the git tags when the package
is installed, so a wrong tag or a wrong setting changes every book, and
nothing else notices. This check works the version out a second time, from
git alone, and stops the build when the two do not agree.

The rule: only a version tag counts (v1.2.3, v1.2.3-beta1, v1.2.3-rc1).

    built on a version tag        the version is the tag's
                                  (v1.2.3 -> 1.2.3, v1.2.3-beta1 -> 1.2.3b1)
    built N commits after one     a development version that names the next
                                  one and the commit
                                  (v0.10.0 + 220 -> 0.10.1.dev220+g<commit>)

Why it exists: on 2026-12-01 a tag named "test-build-2026-07" was read as
version 7, and every book of a test build said "8.dev46".

Usage:
    python scripts/check_version.py            # the installed package
    python scripts/check_version.py VERSION    # a version given by hand

Exit code 1 when the version is not what the tags say. Stdlib only.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)(\d+))?$")
STAGE = {"alpha": "a", "beta": "b", "rc": "rc"}


def fail(message: str) -> None:
    print(f"check_version: {message}", file=sys.stderr)
    sys.exit(1)


def describe() -> tuple[str, int, str]:
    """(newest version tag, commits since it, short commit) from git."""
    proc = subprocess.run(
        ["git", "describe", "--tags", "--long", "--match", "v[0-9]*"],
        cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        fail("git finds no version tag (v1.2.3). A shallow checkout has no "
             "tags: the build needs the whole history (fetch-depth: 0).\n"
             + proc.stderr.strip())
    m = re.fullmatch(r"(.+)-(\d+)-g([0-9a-f]+)", proc.stdout.strip())
    if not m:
        fail(f"cannot read git's answer: {proc.stdout.strip()!r}")
    return m.group(1), int(m.group(2)), m.group(3)


def expected(tag: str, distance: int) -> str:
    """The version a build must carry: exact on the tag, else its prefix."""
    m = TAG.fullmatch(tag)
    if not m:
        fail(f"the newest version tag is '{tag}', which is not of the form "
             f"v1.2.3, v1.2.3-alpha1, v1.2.3-beta1 or v1.2.3-rc1")
    major, minor, patch, stage, number = m.groups()
    if distance == 0:
        return f"{major}.{minor}.{patch}" + (
            f"{STAGE[stage]}{int(number)}" if stage else "")
    if stage:   # after a pre-release: the next pre-release, in development
        return f"{major}.{minor}.{patch}{STAGE[stage]}{int(number) + 1}.dev{distance}+g"
    return f"{major}.{minor}.{int(patch) + 1}.dev{distance}+g"


def main() -> None:
    if len(sys.argv) > 2:
        fail("usage: check_version.py [VERSION]")
    if len(sys.argv) == 2:
        version = sys.argv[1]
    else:
        from importlib.metadata import PackageNotFoundError
        from importlib.metadata import version as installed
        try:
            version = installed("quran-ebook")
        except PackageNotFoundError:
            fail("the package quran-ebook is not installed here")
    tag, distance, commit = describe()
    want = expected(tag, distance)
    if distance == 0:
        ok = version == want
        said = f"exactly {want}"
    else:
        # The commit follows the "+g"; a date may follow an uncommitted tree.
        rest = version[len(want):] if version.startswith(want) else ""
        ok = bool(rest) and (commit.startswith(rest.split(".")[0])
                             or rest.split(".")[0].startswith(commit))
        said = f"{want}{commit}"
    where = "on it" if distance == 0 else f"{distance} commits back"
    if not ok:
        fail(f"the books of this build would say version {version}.\n"
             f"  The newest version tag is {tag} ({where}), so it must be "
             f"{said}.\n"
             f"  Look for a tag that is not a version but was read as one "
             f"(git tag -l), and at the version settings in pyproject.toml.")
    print(f"version {version}: as the tags say (the newest version tag is "
          f"{tag}, {where})")


if __name__ == "__main__":
    main()
