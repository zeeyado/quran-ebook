#!/usr/bin/env python3
"""Write the text of a GitHub release: short, with links to the rest.

The text is RELEASE_NOTES.md, then a few direct links ("Pick a book"),
then where to find everything else: BOOKS.md (the table of every book),
the OPDS catalog, the word dictionary, renamed-files.csv (old file name,
new file name) and KNOWN_ISSUES.md (what is known to be wrong in a text,
and what was changed). The full tables are no longer copied in here: with
a few hundred books they made a text longer than GitHub accepts.

Guards (each fails with exit 1, and all of them run in the first seconds
of the release workflow, before anything is built):
- the first line of RELEASE_NOTES.md must name the tag, and must not say
  DRAFT (the previous release's notes, or unfinished ones, never ship);
- every picked book must be in the release set;
- exactly one word dictionary zip must be in release/ (it is attached);
- KNOWN_ISSUES.md must be in the repository (the text links it);
- the text must stay under MAX_CHARS. GitHub cuts a release text at
  125,000 characters without a word.

A late run (after the catalog exists) also checks every picked file name
against the catalog.

Usage:
    python scripts/gen_release_body.py v1.0.0 > release_body.md
    python scripts/gen_release_body.py v1.0.0-beta1 --rehearsal > release_body.md

--rehearsal is for a pre-release (v1.0.0-alpha1, v1.0.0-beta1, v1.0.0-rc1):
the notes may still say DRAFT, their first line needs to name only the
version the pre-release is for, and the text opens with a line that says
it is a pre-release. The stage must be alpha, beta or rc with a number,
because the version inside the books is read from the tag. A pre-release
publishes no OPDS catalog (the stable one changes over with the release),
so its text names the catalog of the test builds, and says so.

Stdlib only: the workflow runs this before anything is installed.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from quran_ebook.release_set import (  # noqa: E402
    DEFAULT_NAME,
    read_release_set,
    word_dictionary,
)

REPO_URL = "https://github.com/zeeyado/quran-ebook"
OPDS_URL = "https://zeeyado.github.io/quran-ebook/opds/root.xml"
# The catalog of the test channel (scripts/publish.py: the channel "test").
TEST_OPDS_URL = "https://zeeyado.github.io/quran-ebook/test/opds/root.xml"
# The page of known issues in the texts (quran-ebook texts page writes it).
KNOWN_ISSUES = "KNOWN_ISSUES.md"
# GitHub's own limit is 125,000 characters; stay well under it.
MAX_CHARS = 100_000
# Above this the text is no longer "short": say so, but do not fail.
SHORT_CHARS = 15_000

# A pre-release tag: the version, a hyphen, a stage and its number. Only
# these stages: the build reads the version of the books from the tag, and
# v1.0.0-beta1 becomes 1.0.0b1 there, while a free word would not parse.
PRE_RELEASE = re.compile(r"^(v\d+\.\d+\.\d+)-(alpha|beta|rc)(\d+)$")
STAGE_NAMES = {"alpha": "alpha", "beta": "beta", "rc": "release candidate"}

# The direct links of "Pick a book": config, file name, label. Every pick
# must be a book of the release set: a book that is suspended there loses
# its line here (2026-12-02: the book with the abridged Ibn Kathir in its
# popups), or a tag's run stops in its first seconds.
PICKS = [
    ("configs/arabic/hafs_ayah.yaml",
     "quran_hafs-uthmani_kfgqpc_ayah_ar.epub",
     "Arabic, one ayah per paragraph"),
    ("configs/arabic/hafs_inline.yaml",
     "quran_hafs-uthmani_kfgqpc_flow_ar.epub",
     "Arabic, flowing text"),
    ("configs/bilingual/en_sahih.yaml",
     "quran_hafs-uthmani_kfgqpc_ayah-inline_ar-en-sahih.epub",
     "Arabic with English under each ayah (Sahih International)"),
    ("configs/interactive/en_sahih.yaml",
     "quran_hafs-uthmani_kfgqpc_flow-popup_ar-en-sahih.epub",
     "Arabic, flowing text, with the English in a popup (Sahih International)"),
    ("configs/wbw/en_sahih.yaml",
     "quran_hafs-uthmani_kfgqpc_word-inline_ar-en-sahih.epub",
     "Word by word, English"),
    ("configs/arabic/indopak_ayah.yaml",
     "quran_hafs-indopak_nastaleeq_ayah_ar.epub",
     "IndoPak script, Arabic (beta)"),
    ("configs/wbw/en_indopak.yaml",
     "quran_hafs-indopak_nastaleeq_word-inline_ar-en-sahih.epub",
     "IndoPak script, word by word, English (beta)"),
    ("configs/arabic/warsh_ayah.yaml",
     "quran_warsh-uthmani_kfgqpc_ayah_ar.epub",
     "Warsh, Arabic (beta)"),
]


def fail(message: str) -> None:
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def read_notes(tag: str, rehearsal: bool) -> str:
    path = ROOT / "RELEASE_NOTES.md"
    if not path.exists():
        fail("RELEASE_NOTES.md is missing")
    notes = path.read_text(encoding="utf-8").strip()
    first_line = notes.splitlines()[0] if notes else ""
    # A pre-release (v1.2.3-beta1, v1.2.3-rc1) rehearses the notes of v1.2.3.
    wanted = tag
    if rehearsal:
        match = PRE_RELEASE.match(tag)
        if not match:
            fail(f"'{tag}' is not a pre-release tag. Name it like v1.2.3-beta1 "
                 f"or v1.2.3-rc1 (alpha, beta or rc, with a number): the "
                 f"version inside the books is read from the tag.")
        wanted = match.group(1)
    if not re.search(rf"(?<![\w.]){re.escape(wanted)}(?![\w.-])", first_line):
        fail(f"RELEASE_NOTES.md first line does not name '{wanted}': the notes "
             f"are stale. Update them before tagging.\n  first line: {first_line!r}")
    if "DRAFT" in first_line and not rehearsal:
        fail(f"RELEASE_NOTES.md is still marked DRAFT. Finish it before tagging {tag}.")
    return notes


def check_picks() -> None:
    listed = set(read_release_set(ROOT / DEFAULT_NAME))
    missing = [config for config, _file, _label in PICKS if config not in listed]
    if missing:
        fail(f"picked books are not in {DEFAULT_NAME}: {missing}")
    catalog_path = ROOT / "output" / "catalog.json"
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        files = {v["filename"] for v in catalog["variants"]}
        unknown = [file for _config, file, _label in PICKS if file not in files]
        if unknown:
            fail(f"picked files are not in the catalog: {unknown}")


def dictionary_name() -> str:
    """The file name of the word dictionary zip that the release attaches."""
    try:
        return word_dictionary(ROOT).name
    except ValueError as e:
        fail(f"the word dictionary: {e}")


def pre_release_line(tag: str) -> str:
    """The first line of a pre-release's text: what it is, and where the
    last finished release is."""
    version, stage, number = PRE_RELEASE.match(tag).groups()
    return (f"**This is a pre-release of {version} ({STAGE_NAMES[stage]} {number}).** "
            f"The books are complete and checked, but details can still change "
            f"before {version}. The last finished release is "
            f"[here]({REPO_URL}/releases/latest). Found a problem? "
            f"[Tell us]({REPO_URL}/issues).")


def catalog_line(tag: str) -> str:
    """Where KOReader finds the books. The stable catalog is published by a
    release alone, so a pre-release's text names the catalog of the test
    builds and says what that one serves."""
    line = "**In KOReader** you can browse and download the books on the device: "
    pre = PRE_RELEASE.match(tag)
    if not pre:
        return line + f"add `{OPDS_URL}` to its OPDS catalogs."
    return (line + f"add `{TEST_OPDS_URL}` to its OPDS catalogs. Until {pre.group(1)} "
            "is released, that catalog serves the test builds: the books of this "
            "pre-release, or newer ones.")


def render(tag: str, notes: str) -> str:
    assets = f"{REPO_URL}/releases/download/{tag}"
    n_books = len(read_release_set(ROOT / DEFAULT_NAME))
    dictionary = dictionary_name()
    if not (ROOT / KNOWN_ISSUES).is_file():
        fail(f"{KNOWN_ISSUES} is not in the repository: the release text links it "
             f"(quran-ebook texts page writes it)")
    lines = [pre_release_line(tag), ""] if PRE_RELEASE.match(tag) else []
    lines += [notes, ""]
    # What changed in the books since the release before, by the record
    # (the build's keep step writes it; not there in the first seconds of
    # a run, when this text is only checked, nor for a pre-release, which
    # is compared with nothing)
    changes = ROOT / "output" / "books-changes.md"
    if changes.is_file():
        lines += [changes.read_text(encoding="utf-8").rstrip("\n"), ""]
    lines += ["## Pick a book", ""]
    lines += [f"- [{label}]({assets}/{file})" for _config, file, label in PICKS]
    lines += [
        "",
        f"**All {n_books} books**, by language and layout: "
        f"[BOOKS.md]({REPO_URL}/blob/{tag}/BOOKS.md). "
        "Every file is also in the list of assets below.",
        "",
        catalog_line(tag),
        "",
        "**Word dictionary** for KOReader: long-press a word to see its meaning "
        f"and grammar. One file serves all three scripts: [{dictionary}]"
        f"({assets}/{dictionary}). How to install it: "
        f"[README]({REPO_URL}/blob/{tag}/README.md#word-dictionary).",
        "",
        "**Old file names.** The books that v0.10.0 published have new names. "
        f"[renamed-files.csv]({assets}/renamed-files.csv) lists the old and "
        "the new name of each one.",
        "",
        "**Known issues.** What is known to be wrong in a translation and is not "
        "fixed, and every ayah that was changed with what the change rests on: "
        f"[{KNOWN_ISSUES}]({REPO_URL}/blob/{tag}/{KNOWN_ISSUES}).",
        "",
        f"Reader settings and the KOReader plugin: see the "
        f"[README]({REPO_URL}/blob/{tag}/README.md).",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if len(args) != 1 or flags - {"--rehearsal"}:
        print("Usage: gen_release_body.py <tag> [--rehearsal]", file=sys.stderr)
        sys.exit(1)
    tag = args[0]

    notes = read_notes(tag, "--rehearsal" in flags)
    check_picks()
    body = render(tag, notes)
    size = len(body)
    print(f"release text: {size:,} characters (limit {MAX_CHARS:,})", file=sys.stderr)
    if size > MAX_CHARS:
        fail(f"the release text has {size:,} characters; the limit is {MAX_CHARS:,} "
             f"(GitHub cuts at 125,000). Shorten RELEASE_NOTES.md.")
    if size > SHORT_CHARS:
        print(f"note: over {SHORT_CHARS:,} characters. The release page should be "
              "short; long lists belong in BOOKS.md.", file=sys.stderr)
    sys.stdout.write(body)


if __name__ == "__main__":
    main()
