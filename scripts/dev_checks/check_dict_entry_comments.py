#!/usr/bin/env python3
"""Verify the hidden comments of the word dictionary's entries.

A word's entry begins "<!-- ref:S:A:W,S:A:W --><!-- radicals:ROOT -->": the
places where the word stands, then its root (since 2026-12-18). The rules
are written down in tools/build_dictionary.py, "The hidden comments of a
word's entry". This check reads a built dictionary and counts, over every
entry:

1. The kinds of entry: a word's entry begins with its place comment; a
   lemma's, a root's and a grammar term's entry begin with their own first
   words and have no hidden comment.
2. The root comment: every word's entry with a visible root line has it,
   directly after the place comment, with the root the visible line says;
   no other entry has it; it keeps its own rules (the key, Arabic letters
   alone, nothing that would end a tag or break an HTML comment).
3. The readers from before the root comment: each of them reads an entry
   with the comment exactly as it reads the same entry without it. Their
   patterns are copied below from the code that holds them: the KOReader
   plugin's readers of the root and of the place (Lua patterns, written
   here as the same patterns over bytes), the line by which its text mode
   drops comments, KOReader's own plain-text maker, and this repository's
   two readers (check_word_dict.py, quran_ebook.dictionary_popup).
4. With --against: the dictionary has the headwords of the other build in
   the same order, and no entry differs from the other build's in anything
   but the root comment.

    python scripts/dev_checks/check_dict_entry_comments.py
        [--dict BASE] [--against BASE]

BASE is a dictionary's path without its endings (.idx, .dict.dz); the
default is output/stardict/quran_qpc_en. Exit code 0 when everything holds.
"""
import argparse
import gzip
import re
import struct
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))
from quran_ebook.dictionary_popup import shown_arabic_words  # noqa: E402

# The contract, written out here a second time on purpose: a change of the
# key in the builder alone makes this check fail.
KEY = "radicals"
KEY_OPEN = f"<!-- {KEY}:".encode()
ROOT_LETTERS = re.compile("[\u0621-\u063A\u0641-\u064A]+")
PLACE_AT_START = re.compile(
    rb"<!-- ref:[0-9]+:[0-9]+:[0-9]+(?:,[0-9]+:[0-9]+:[0-9]+)* -->")
ROOT_COMMENT = re.compile(rb"<!-- " + KEY.encode() + rb":(.*?) -->", re.S)
KINDS = {
    "lemma": b"<i>Lemma</i>",
    "root": b"<i>Root</i>",
    "grammar term": b"<i>Grammar term used in these entries</i>",
}

# --- the readers from before the root comment -----------------------------
# A Lua pattern reads bytes: %s is the six ASCII blanks, %d the ten digits,
# "." any byte (a line end too), "-" the shortest repeat.
_BLANK = rb"[ \t\n\v\f\r]"
_LRM = "‎".encode()
_VISIBLE_ROOT = re.compile(rb"root:" + _BLANK + rb"*([^<\n]+)")  # "root:%s*([^<\n]+)"
_FIRST_WORD = re.compile(_BLANK + rb"*([^ \t\n\v\f\r]+)")         # "^%s*(%S+)"
_PLACE_FIRST = re.compile(rb"<!-- ref:([0-9]+):([0-9]+):([0-9]+)")  # "<!%-%- ref:(%d+):(%d+):(%d+)"
_PLACE_LIST = re.compile(rb"<!-- ref:([0-9:,]+)")                 # "<!%-%- ref:([%d:,]+)"
_PLACE_COMMENT = re.compile(rb"<!-- ref:(.*?) -->", re.S)         # "<!%-%- ref:(.-) %-%->"
_COMMENTS = re.compile(rb"<!--.*?-->\n?", re.S)                   # "<!%-%-.-%-%->\n?"
_TAGS = re.compile(rb"<[^>]*>")                                   # "<[^>]*>"
_RANGE_HEAD = re.compile(_BLANK + rb"*<!-- range:[^>]*-->")       # "^%s*<!%-%- range:[^>]*%-%->"
_RANGE = re.compile(rb"<!-- range:([0-9]+):([0-9]+)-([0-9]+) -->")
_OWN_PLACE = re.compile(r"<!-- ref:([^>]*?) -->")                 # check_word_dict.py


def visible_root(entry: bytes) -> bytes | None:
    """The plugin's reader of the visible root line, as every build of the
    plugin from before the root comment has it: the text after the first
    "root:", up to a tag or a line end; the direction mark dropped; the
    first word; its dashes dropped."""
    m = _VISIBLE_ROOT.search(entry)
    if not m:
        return None
    m = _FIRST_WORD.match(m.group(1).replace(_LRM, b""))
    if not m:
        return None
    return m.group(1).replace(b"-", b"") or None


def readings(entry: bytes) -> dict:
    """What each reader from before the root comment takes from an entry."""
    text = entry.decode("utf-8")
    first = _PLACE_FIRST.search(entry)
    places = _PLACE_LIST.search(entry)
    comment = _PLACE_COMMENT.search(entry)
    own = _OWN_PLACE.match(text)
    return {
        "the plugin's root": visible_root(entry),
        "the plugin's first place": first.groups() if first else None,
        "the plugin's list of places": places.group(1) if places else None,
        # the position filter, and the same lines in the packaged plugin 1.10
        "the plugin's places for the position filter":
            [p for p in comment.group(1).split(b",") if p] if comment else None,
        # the choice by word: every place comment, split at commas and blanks
        "the plugin's places for the choice by word":
            [p for c in _PLACE_COMMENT.finditer(entry)
             for p in re.split(rb"[, \t\n\v\f\r]+", c.group(1)) if p],
        "the plugin's test for a word's entry": b"<!-- ref:" in entry,
        "the plugin's text mode": _COMMENTS.sub(b"", entry),
        "KOReader's plain text": _TAGS.sub(b"", entry),
        "the plugin's range of a tafsir entry":
            (bool(_RANGE_HEAD.match(entry)), bool(_RANGE.search(entry))),
        "this repository's place reader": own.group(1) if own else None,
        "this repository's shown Arabic words": sorted(shown_arabic_words(text)),
    }


def load(base: str) -> tuple[list[tuple[bytes, int, int]], bytes]:
    """(the index's records as (headword, offset, size), the entries' bytes).

    The packed file is read when there is one: it is what the builder leaves
    and what is published; a plain .dict beside it is a leftover.
    """
    idx = Path(f"{base}.idx").read_bytes()
    packed = Path(f"{base}.dict.dz")
    raw = gzip.open(packed).read() if packed.exists() else Path(f"{base}.dict").read_bytes()
    records = []
    i = 0
    while i < len(idx):
        j = idx.index(b"\0", i)
        off, size = struct.unpack(">II", idx[j + 1:j + 9])
        records.append((idx[i:j], off, size))
        i = j + 9
    return records, raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dict", default=str(ROOT / "output" / "stardict" / "quran_qpc_en"),
                        help="the dictionary to check: its path without the endings")
    parser.add_argument("--against",
                        help="another build of it: no entry may differ from that "
                             "build's in anything but the root comment")
    args = parser.parse_args()

    fails: list[str] = []
    if ("root:" in KEY_OPEN.decode() or KEY in ("ref", "range")
            or not KEY.isascii() or not KEY.isalpha()):
        fails.append(f"the key {KEY!r} breaks its own rule")

    records, raw = load(args.dict)
    entries = {}
    for _word, off, size in records:
        entries.setdefault((off, size), raw[off:off + size])
    n = Counter()
    bad = Counter()
    differs = Counter()
    samples: dict[str, str] = {}

    def note(what: str, entry: bytes) -> None:
        bad[what] += 1
        samples.setdefault(what, entry[:160].decode("utf-8", "replace"))

    for entry in entries.values():
        n["entries"] += 1
        place = PLACE_AT_START.match(entry)
        keys = entry.count(KEY_OPEN)
        if place:
            n["a word's entries"] += 1
        else:
            kind = next((k for k, head in KINDS.items() if entry.startswith(head)), None)
            if kind is None:
                note("an entry of no known kind", entry)
            else:
                n[f"a {kind}'s entries"] += 1
            if b"<!--" in entry:
                note("a hidden comment in an entry that is not a word's", entry)
            if visible_root(entry):
                n["entries with a visible root line and no place"] += 1
            continue
        if entry.count(b"<!-- ref:") != 1:
            note("a word's entry with more than one place comment", entry)
        if entry.count(b"<!--") != 1 + keys:
            note("a word's entry with a hidden comment that is neither its place nor its root", entry)
        root = visible_root(entry[place.end():].replace(
            ROOT_COMMENT.match(entry, place.end()).group(0), b"", 1)
            if ROOT_COMMENT.match(entry, place.end()) else entry[place.end():])
        if root:
            n["a word's entries with a visible root line"] += 1
        if keys == 0:
            if root:
                note("a word's entry with a visible root line and no root comment", entry)
            continue
        n["entries with the root comment"] += 1
        if keys != 1:
            note("more than one root comment in an entry", entry)
        m = ROOT_COMMENT.match(entry, place.end())
        if not m:
            note("a root comment that does not stand directly after the place comment", entry)
            continue
        comment, value = m.group(0), m.group(1)
        inside = comment[len(b"<!--"):-len(b"-->")]
        if not ROOT_LETTERS.fullmatch(value.decode("utf-8", "replace")):
            note("a root comment whose root is not Arabic letters alone", entry)
        if b"root:" in comment or b">" in inside or b"--" in inside or inside.endswith(b"-"):
            note("a root comment that breaks the rules of its form", entry)
        if value != root:
            note("a root comment that says another root than the visible line", entry)
        # the readers from before: with the comment as without it
        without = entry[:m.start()] + entry[m.end():]
        was, now = readings(without), readings(entry)
        n["entries read with and without the comment"] += 1
        for reader, result in was.items():
            if now[reader] != result:
                differs[reader] += 1
                samples.setdefault(reader, entry[:160].decode("utf-8", "replace"))
        if now["the plugin's root"] != value:
            note("an older reader does not find the comment's root in the visible line", entry)

    rooted = n["a word's entries with a visible root line"]
    commented = n["entries with the root comment"]
    print(f"index records: {len(records)} | entries: {n['entries']}")
    for kind in ("a word's entries", "a lemma's entries", "a root's entries", "a grammar term's entries"):
        print(f"  {kind}: {n[kind]}")
    print(f"a word's entries with a visible root line: {rooted}")
    print(f"entries with the root comment: {commented}")
    print(f"entries read by the older readers with and without the comment: "
          f"{n['entries read with and without the comment']}")
    if commented != rooted:
        fails.append(f"{commented} entries have the root comment, {rooted} word entries have a "
                     f"visible root line" + (" (a build from before the root comment?)" if not commented else ""))
    if not n["a word's entries"] or not rooted:
        fails.append("no word's entry, or none with a root: nothing was checked")
    for what, count in sorted(bad.items()):
        fails.append(f"{count} x {what}, for example: {samples[what]!r}")
    for reader, count in sorted(differs.items()):
        fails.append(f"{count} entries are read differently with the root comment by "
                     f"{reader}, for example: {samples[reader]!r}")
    print("older readers that read an entry differently with the comment: "
          f"{sum(1 for c in differs.values() if c)} of {len(readings(b''))}")

    if args.against:
        other_records, other_raw = load(args.against)
        words, other_words = [r[0] for r in records], [r[0] for r in other_records]
        if words != other_words:
            first = next((i for i, (a, b) in enumerate(zip(words, other_words)) if a != b),
                         min(len(words), len(other_words)))
            fails.append(f"the headwords differ from the other build's ({len(words)} and "
                         f"{len(other_words)} records; the first difference at record {first})")
        same = only_comment = other = 0
        for (_w, off, size), (_ow, o_off, o_size) in zip(records, other_records):
            mine, theirs = raw[off:off + size], other_raw[o_off:o_off + o_size]
            if mine == theirs:
                same += 1
            elif ROOT_COMMENT.sub(b"", mine, count=1) == ROOT_COMMENT.sub(b"", theirs, count=1):
                only_comment += 1
            else:
                other += 1
                samples.setdefault("against", mine[:160].decode("utf-8", "replace"))
        print(f"against the other build, by index record: {same} entries the same, "
              f"{only_comment} differ in the root comment alone, {other} differ in something else")
        if other:
            fails.append(f"{other} index records have an entry that differs from the other build's "
                         f"in more than the root comment, for example: {samples['against']!r}")

    for f in fails:
        print("FAIL:", f)
    print("PASS" if not fails else "FAIL")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
