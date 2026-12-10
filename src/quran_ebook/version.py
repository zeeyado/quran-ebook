"""The version of the code that builds a book.

Every book names the version of the tool that built it: on its title page,
and in its package file (the "generator" line). The builder works that
version out from the git tags of its own tree, when it builds.

Until 2026-12 it took the installed package's version instead, which is
worked out once, when the package is installed. An editable install made
in July kept that July version, and every book built on that machine since
carried it, whatever the code that built it: a reader's plugin then offered
the channel's books as updates of newer ones (2026-12-09). On GitHub every
run installs the package afresh, so its books carry the same version as
before.

The rule is the one of the package's install (hatch-vcs, with the git
command in pyproject.toml): only a version tag counts (v1.2.3,
v1.2.3-alpha1, v1.2.3-beta1, v1.2.3-rc1).

    built on a version tag        the tag's version
                                  (v1.2.3 -> 1.2.3, v1.2.3-beta1 -> 1.2.3b1)
    N commits after one           a development version of the next one,
                                  and the commit
                                  (v0.10.0 + 220 -> 0.10.1.dev220+g<commit>,
                                   v1.0.0-beta1 + 4 -> 1.0.0b2.dev4+g<commit>)
    with uncommitted changes      as after one, and the day (UTC)
                                  (1.0.0b2.dev4+g<commit>.d20261210;
                                   on the tag itself 1.0.0b2.dev0+...)

Code that does not run from a git checkout of this project (a package
installed from a file) has the installed version. A checkout in which git
finds no version tag (a shallow clone) stops the build: a book would carry
a version that says nothing. scripts/check_version.py holds this rule and
the install's to each other on every run on GitHub.
"""

from __future__ import annotations

import functools
import os
import re
import subprocess
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # <tree>/src/quran_ebook/version.py

TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)(\d+))?")
STAGE = {"alpha": "a", "beta": "b", "rc": "rc"}
_DESCRIBED = re.compile(r"(?P<tag>.+)-(?P<distance>\d+)-g(?P<commit>[0-9a-f]+)")

# git's own variables of a hook or of another program's run can name
# another repository: left out, but for these (the install's tool does the same).
_KEEP_GIT_ENV = ("GIT_CEILING_DIRECTORIES", "GIT_EXEC_PATH", "GIT_SSH",
                 "GIT_SSH_COMMAND", "GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE")


class VersionError(Exception):
    """The version of a checkout cannot be worked out."""


def describe(root: Path = ROOT) -> tuple[str, int, str, bool]:
    """(newest version tag, commits since it, commit, uncommitted changes),
    by the git command of the package's install (pyproject.toml)."""
    with open(root / "pyproject.toml", "rb") as f:
        command = tomllib.load(f)["tool"]["hatch"]["version"]["raw-options"]["git_describe_command"]
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") or k in _KEEP_GIT_ENV}
    try:
        proc = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True)
    except OSError as e:
        raise VersionError(f"git cannot be run in {root}: {e}") from e
    if proc.returncode != 0:
        raise VersionError(
            f"git finds no version tag (v1.2.3) in {root}. A shallow checkout has "
            f"none: a build needs the whole history (git fetch --unshallow --tags; "
            f"on GitHub, fetch-depth: 0).\n  {proc.stderr.strip()}")
    said = proc.stdout.strip()
    dirty = said.endswith("-dirty")
    m = _DESCRIBED.fullmatch(said.removesuffix("-dirty"))
    if not m:
        raise VersionError(f"cannot read git's answer: {said!r}")
    return m["tag"], int(m["distance"]), m["commit"], dirty


def version_from(tag: str, distance: int, commit: str, dirty: bool,
                 now: datetime | None = None) -> str:
    """The version of a tree: its newest version tag, the commits since it,
    its commit, whether it has uncommitted changes (the rule above)."""
    m = TAG.fullmatch(tag)
    if not m:
        raise VersionError(
            f"the newest version tag is '{tag}', which is not of the form v1.2.3, "
            f"v1.2.3-alpha1, v1.2.3-beta1 or v1.2.3-rc1")
    major, minor, patch = (int(n) for n in m.group(1, 2, 3))
    stage, number = m.group(4), m.group(5)
    if distance == 0 and not dirty:
        return f"{major}.{minor}.{patch}" + (f"{STAGE[stage]}{int(number)}" if stage else "")
    if stage:   # after a pre-release: the next pre-release, in development
        public = f"{major}.{minor}.{patch}{STAGE[stage]}{int(number) + 1}.dev{distance}"
    else:
        public = f"{major}.{minor}.{patch + 1}.dev{distance}"
    local = ("g" + commit)[:10]   # the install's tool keeps nine digits at most
    if dirty:
        local += ".d" + (now or _now()).strftime("%Y%m%d")
    return f"{public}+{local}"


def _now() -> datetime:
    """The day of a build with uncommitted changes: SOURCE_DATE_EPOCH when
    it is set (as the install's tool takes it), else today in UTC."""
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return datetime.fromtimestamp(int(epoch), timezone.utc)
    return datetime.now(timezone.utc)


def is_checkout(root: Path = ROOT) -> bool:
    """Whether root is a git checkout of this project (in a worktree .git
    is a file)."""
    return (root / ".git").exists() and (root / "pyproject.toml").is_file()


def version_of_tree(root: Path = ROOT) -> str | None:
    """The version of the checkout at root; None when root is none."""
    if not is_checkout(root):
        return None
    return version_from(*describe(root))


def installed_version() -> str | None:
    """The version the package was installed with, or None."""
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version("quran-ebook")
    except PackageNotFoundError:
        return None


@functools.cache
def build_version() -> str:
    """The version the books of this run carry: the tree's, else the
    installed package's (code that runs from no checkout), else "dev"."""
    return version_of_tree() or installed_version() or "dev"
